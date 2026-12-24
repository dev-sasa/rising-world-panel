import { useRef, useState } from "react";
import { Download as Dl } from "lucide-react";
import { api, apiUrl, hasRole, Job } from "../lib/api";
import { useApp, usePoll } from "../lib/app";
import { bytes, dateTime } from "../lib/format";
import { Badge, Button, Card, confirmAction, Field, inputCls, Modal, Notice, PageHeader, Table } from "../components/ui";

interface World { name: string; size: number; modified: number | null; active: boolean; pending?: boolean }

export default function Worlds() {
  const { t, me, fail, toast, track } = useApp();
  const { data, reload } = usePoll<{ worlds: World[]; server_running: boolean; active: string | null }>("/worlds", 10000);
  const [dlg, setDlg] = useState<null | "create" | { kind: "rename" | "copy"; world: string }>(null);
  const [name, setName] = useState("");
  const [mode, setMode] = useState("Survival");
  const [seed, setSeed] = useState("");
  const file = useRef<HTMLInputElement>(null);
  const [importName, setImportName] = useState("");
  const admin = hasRole(me?.role, "admin");

  const run = async (p: () => Promise<unknown>, ok: string) => { try { await p(); toast("ok", ok); reload(); } catch (e) { fail(e); } };

  async function submit() {
    if (dlg === "create") await run(async () => { const r = await api<{ note: string }>("/worlds", { body: { name, game_mode: mode, seed } }); toast("info", r.note); }, "Welt angelegt und aktiviert");
    else if (dlg) {
      if (dlg.kind === "rename") await run(() => api(`/worlds/${encodeURIComponent(dlg.world)}/rename`, { body: { new_name: name } }), "Umbenannt");
      else { try { track(await api<Job>(`/worlds/${encodeURIComponent(dlg.world)}/copy`, { body: { new_name: name } }), reload); } catch (e) { fail(e); } }
    }
    setDlg(null); setName("");
  }
  async function upload() {
    const f = file.current?.files?.[0];
    if (!f) return;
    const form = new FormData();
    form.append("file", f); form.append("name", importName);
    try { track(await api<Job>("/worlds/import", { form }), reload); toast("info", "Import gestartet"); } catch (e) { fail(e); }
    if (file.current) file.current.value = "";
  }

  if (!data) return null;
  return (
    <div className="space-y-3">
      <PageHeader title={t("Welten")}>{admin && <Button variant="primary" onClick={() => { setName(""); setDlg("create"); }}>{t("Neue Welt")}</Button>}</PageHeader>
      {data.server_running && <Notice kind="warn">Server läuft: Änderungen an der aktiven Welt „{data.active}“ (Kopieren, Exportieren) sind gesperrt, um Datenverlust zu vermeiden.</Notice>}
      <Card>
        <Table head={["Name", "Größe", "Zuletzt geändert", "Status", ""]}>
          {data.worlds.map((w) => (
            <tr key={w.name}>
              <td className="px-2 py-2 font-medium">{w.name}</td><td className="px-2">{w.pending ? "–" : bytes(w.size)}</td><td className="px-2">{dateTime(w.modified)}</td>
              <td className="px-2">{w.active ? <Badge color="green">{t("Aktiv")}</Badge> : null}{w.pending && <Badge color="yellow">{t("wird beim Start erzeugt")}</Badge>}</td>
              <td className="space-x-1 whitespace-nowrap px-2 text-right">
                {admin && !w.pending && <>
                  {!w.active && <Button onClick={async () => { if (await confirmAction(t("„{n}“ als aktive Welt setzen (World_Name)? Wirksam nach Neustart.", { n: w.name }), { danger: false })) run(() => api(`/worlds/${encodeURIComponent(w.name)}/activate`, { method: "POST" }), "Aktiviert"); }}>{t("Aktivieren")}</Button>}
                  <Button onClick={() => { setName(w.name + "_Kopie"); setDlg({ kind: "copy", world: w.name }); }}>{t("Kopieren")}</Button>
                  {!w.active && <Button onClick={() => { setName(w.name); setDlg({ kind: "rename", world: w.name }); }}>{t("Umbenennen")}</Button>}
                  <a href={apiUrl(`/worlds/${encodeURIComponent(w.name)}/export`)}><Button><Dl className="h-4 w-4" />{t("Exportieren")}</Button></a>
                  {!w.active && <Button variant="danger" onClick={async () => { if (await confirmAction(<>{t("Welt")} <b>{w.name}</b> {t("löschen? Sie wird in den Papierkorb im Backup-Verzeichnis verschoben.")}</>, { typeToConfirm: w.name, label: t("Löschen") })) run(() => api(`/worlds/${encodeURIComponent(w.name)}`, { method: "DELETE", body: { confirm: w.name } }), "Gelöscht (Papierkorb)"); }}>{t("Löschen")}</Button>}
                </>}
              </td>
            </tr>
          ))}
        </Table>
      </Card>
      {admin && (
        <Card title="Singleplayer-Spielstand oder Welt importieren (ZIP)">
          <div className="grid gap-3 md:grid-cols-3">
            <Field label="ZIP-Datei"><input ref={file} type="file" accept=".zip" className={inputCls} /></Field>
            <Field label="Name der Welt (optional)" hint="Standard: Ordnername im ZIP"><input className={inputCls} value={importName} onChange={(e) => setImportName(e.target.value)} /></Field>
            <div className="flex items-end"><Button variant="primary" onClick={upload}>{t("Importieren")}</Button></div>
          </div>
          <p className="mt-2 text-xs text-neutral-500">{t("Der gesamte Spielstand (Gebäude, Gegenstände, Gelände, Spielerdaten) wird unverändert übernommen; bestehende Welten werden nie überschrieben.")}</p>
        </Card>
      )}
      {dlg && (
        <Modal title={dlg === "create" ? "Neue Welt" : dlg.kind === "rename" ? "Welt umbenennen" : "Welt kopieren"} onClose={() => setDlg(null)}>
          <div className="space-y-3">
            <Field label="Name" hint="Buchstaben, Ziffern, Leerzeichen, _ . -"><input className={inputCls} value={name} onChange={(e) => setName(e.target.value)} autoFocus /></Field>
            {dlg === "create" && <>
              <Field label="Spielmodus"><select className={inputCls} value={mode} onChange={(e) => setMode(e.target.value)}><option value="Survival">{t("Survival")}</option><option value="Creative">{t("Kreativ")}</option></select></Field>
              <Field label="Seed (optional)"><input className={inputCls} value={seed} onChange={(e) => setSeed(e.target.value)} /></Field>
              <Notice>{t("Rising World erzeugt die Welt beim nächsten Serverstart. Der Server muss gestoppt sein.")}</Notice>
            </>}
            <div className="flex justify-end"><Button variant="primary" disabled={!name.trim()} onClick={submit}>{t("Bestätigen")}</Button></div>
          </div>
        </Modal>
      )}
    </div>
  );
}
