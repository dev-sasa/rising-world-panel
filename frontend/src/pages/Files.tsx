import { useEffect, useRef, useState } from "react";
import { ArrowUp, File as FileIcon, Folder } from "lucide-react";
import { api, apiUrl } from "../lib/api";
import { useApp } from "../lib/app";
import { bytes, dateTime, joinPath, parentPath } from "../lib/format";
import { Button, Card, confirmAction, Empty, inputCls, Modal, PageHeader, Table } from "../components/ui";

interface Item { name: string; is_dir: boolean; is_link: boolean; size: number; modified: number }
interface Root { id: string; name: string; path: string }

export default function Files() {
  const { t, fail, toast } = useApp();
  const [roots, setRoots] = useState<Root[]>([]);
  const [root, setRoot] = useState("");
  const [path, setPath] = useState("");
  const [items, setItems] = useState<Item[]>([]);
  const [sel, setSel] = useState<string[]>([]);
  const [edit, setEdit] = useState<{ path: string; text: string } | null>(null);
  const up = useRef<HTMLInputElement>(null);

  useEffect(() => { api<Root[]>("/files/roots").then((r) => { setRoots(r); if (r[0]) setRoot(r[0].id); }).catch(fail); }, [fail]);
  async function load(p = path, r = root) {
    if (!r) return;
    try { const d = await api<{ path: string; items: Item[] }>("/files/list", { params: { root: r, path: p } }); setItems(d.items); setPath(d.path); setSel([]); } catch (e) { fail(e); }
  }
  useEffect(() => { load("", root); /* eslint-disable-next-line */ }, [root]);

  const act = async (fn: () => Promise<unknown>, ok?: string) => { try { await fn(); if (ok) toast("ok", ok); load(); } catch (e) { fail(e); } };
  const open = async (it: Item) => {
    const p = joinPath(path, it.name);
    if (it.is_dir) return load(p);
    try { const r = await api<{ text: string }>("/files/read", { params: { root, path: p } }); setEdit({ path: p, text: r.text }); } catch (e) { fail(e); }
  };
  async function upload(files: FileList | null) {
    if (!files) return;
    for (const f of Array.from(files)) {
      const form = new FormData(); form.append("root", root); form.append("path", path); form.append("file", f);
      await act(() => api("/files/upload", { form }), t("{f} hochgeladen", { f: f.name }));
    }
    if (up.current) up.current.value = "";
  }

  return (
    <div className="space-y-3">
      <PageHeader title={t("Dateien")}>
        {roots.length > 1 && <select className={`${inputCls} w-auto`} value={root} onChange={(e) => setRoot(e.target.value)}>{roots.map((r) => <option key={r.id} value={r.id}>{r.path}</option>)}</select>}
        <Button onClick={() => load()}>{t("Aktualisieren")}</Button>
        <Button onClick={async () => { const n = prompt(t("Ordnername")); if (n) act(() => api("/files/mkdir", { body: { root, path, name: n } })); }}>{t("Ordner erstellen")}</Button>
        <Button onClick={() => up.current?.click()}>{t("Hochladen")}</Button>
        <input ref={up} type="file" multiple hidden onChange={(e) => upload(e.target.files)} />
        <Button disabled={sel.length === 0} onClick={async () => { const n = prompt(t("Name des Archivs"), "archiv.zip"); if (n) act(() => api("/files/zip", { body: { root, path, names: sel, archive: n } }), "ZIP erstellt"); }}>{t("ZIP erstellen")}</Button>
      </PageHeader>
      <p className="font-mono text-xs text-neutral-500">{roots.find((r) => r.id === root)?.path}/{path}</p>
      {roots.length === 0 && <Empty>{t("Keine Verzeichnisse freigegeben (Einstellungen → file_roots).")}</Empty>}
      <Card>
        <Table head={["", "Name", "Größe", "Geändert", ""]}>
          {path && <tr><td /><td className="px-2 py-1.5"><button className="flex items-center gap-1" onClick={() => load(parentPath(path))}><ArrowUp className="h-4 w-4" />..</button></td><td /><td /><td /></tr>}
          {items.map((it) => (
            <tr key={it.name}>
              <td className="px-2"><input type="checkbox" checked={sel.includes(it.name)} onChange={(e) => setSel(e.target.checked ? [...sel, it.name] : sel.filter((s) => s !== it.name))} /></td>
              <td className="px-2 py-1.5">
                <button className="flex items-center gap-2 hover:underline disabled:no-underline" disabled={it.is_link} onClick={() => open(it)}>
                  {it.is_dir ? <Folder className="h-4 w-4 text-accent" /> : <FileIcon className="h-4 w-4 text-neutral-400" />}{it.name}{it.is_link && <span className="text-xs text-yellow-500">{t("(Symlink – gesperrt)")}</span>}
                </button>
              </td>
              <td className="px-2">{it.is_dir ? "–" : bytes(it.size)}</td><td className="px-2">{dateTime(it.modified)}</td>
              <td className="space-x-1 whitespace-nowrap px-2 text-right">
                {!it.is_dir && !it.is_link && <a href={apiUrl("/files/download", { root, path: joinPath(path, it.name) })}><Button>{t("Herunterladen")}</Button></a>}
                {it.name.toLowerCase().endsWith(".zip") && <Button onClick={() => act(() => api("/files/unzip", { body: { root, path: joinPath(path, it.name) } }), "Entpackt")}>{t("Entpacken")}</Button>}
                <Button onClick={async () => { const n = prompt(t("Neuer Name"), it.name); if (n && n !== it.name) act(() => api("/files/rename", { body: { root, path: joinPath(path, it.name), new_name: n } })); }}>{t("Umbenennen")}</Button>
                <Button variant="danger" onClick={async () => { if (await confirmAction(<>„{it.name}“ {it.is_dir ? t("und alle Inhalte ") : ""}{t("unwiderruflich löschen?")}</>)) act(() => api("/files/delete", { body: { root, path: joinPath(path, it.name) } }), "Gelöscht"); }}>{t("Löschen")}</Button>
              </td>
            </tr>
          ))}
        </Table>
      </Card>
      {edit && (
        <Modal title={edit.path} onClose={() => setEdit(null)} wide>
          <textarea className={`${inputCls} h-[60vh] font-mono text-xs`} spellCheck={false} value={edit.text} onChange={(e) => setEdit({ ...edit, text: e.target.value })} />
          <div className="mt-3 flex justify-end"><Button variant="primary" onClick={() => act(async () => { await api("/files/write", { method: "PUT", body: { root, path: edit.path, text: edit.text } }); setEdit(null); }, "Gespeichert")}>{t("Speichern")}</Button></div>
        </Modal>
      )}
    </div>
  );
}
