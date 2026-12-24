import { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { useApp, usePoll } from "../lib/app";
import { dateTime } from "../lib/format";
import { Button, Card, confirmAction, Field, inputCls, Notice, PageHeader, Tabs } from "../components/ui";

interface FieldDef {
  key: string; category: string; kind: "string" | "text" | "int" | "float" | "bool" | "enum" | "password" | "list";
  default: string; description: string; options: { value: string; label: string }[] | null; value: string; present: boolean; min?: number; max?: number;
}
interface Cfg { categories: { id: string; label: string; label_en: string }[]; fields: FieldDef[]; unknown: { key: string; value: string }[]; server_running: boolean; path: string }

export default function Config() {
  const { t, lang, fail, toast } = useApp();
  const { data, reload } = usePoll<Cfg>("/config");
  const [vals, setVals] = useState<Record<string, string>>({});
  const [cat, setCat] = useState("general");
  const [expert, setExpert] = useState(false);
  const [raw, setRaw] = useState("");
  const [restart, setRestart] = useState(false);
  const baks = usePoll<{ name: string; modified: number }[]>(expert ? "/config/backups" : null);

  useEffect(() => { if (data) setVals(Object.fromEntries([...data.fields.map((f) => [f.key, f.value]), ...data.unknown.map((u) => [u.key, u.value])])); }, [data]);
  useEffect(() => { if (expert) api<{ text: string }>("/config/raw").then((r) => setRaw(r.text)).catch(fail); }, [expert, fail]);

  const changed = useMemo(() => (data ? Object.keys(vals).filter((k) => {
    const f = data.fields.find((x) => x.key === k);
    const orig = f ? f.value : data.unknown.find((u) => u.key === k)?.value;
    return orig !== undefined && orig !== vals[k];
  }) : []), [vals, data]);

  async function save() {
    if (!data) return;
    try {
      const r = await api<{ changed: string[]; restart_required: boolean; backup: string | null }>("/config", { method: "PUT", body: { values: Object.fromEntries(changed.map((k) => [k, vals[k]])) } });
      toast("ok", t("{n} Einstellung(en) gespeichert. Sicherung: {b}", { n: r.changed.length, b: r.backup ?? "–" }));
      setRestart(r.restart_required);
      reload();
    } catch (e) { fail(e); }
  }
  async function saveRaw() {
    if (!(await confirmAction("Gesamte server.properties überschreiben? Eine Sicherung wird vorher angelegt.", { danger: false, label: "Speichern" }))) return;
    try {
      const r = await api<{ restart_required: boolean }>("/config/raw", { method: "PUT", body: { text: raw } });
      setRestart(r.restart_required); toast("ok", "Gespeichert"); reload(); baks.reload();
    } catch (e) { fail(e); }
  }
  async function restore(name: string) {
    if (!(await confirmAction(t("Sicherung {n} wiederherstellen?", { n: name }), { danger: false }))) return;
    try { const r = await api<{ restart_required: boolean }>("/config/restore", { body: { name } }); setRestart(r.restart_required); toast("ok", "Wiederhergestellt"); reload(); baks.reload(); } catch (e) { fail(e); }
  }

  if (!data) return null;
  const fields = data.fields.filter((f) => f.category === cat);
  const set = (k: string, v: string) => setVals((s) => ({ ...s, [k]: v }));
  return (
    <div className="space-y-3">
      <PageHeader title={t("Konfiguration")}>
        <Button onClick={() => setExpert(!expert)}>{t("Expertenmodus")}: {expert ? t("an") : t("aus")}</Button>
        {!expert && <Button variant="primary" disabled={changed.length === 0} onClick={save}>{t("Speichern")} ({changed.length})</Button>}
      </PageHeader>
      <p className="text-xs text-neutral-500">{data.path} · {t("vor jeder Änderung wird automatisch eine Sicherung angelegt.")}</p>
      {(restart || (data.server_running && changed.length > 0)) && <Notice kind="warn">{t("Der Server läuft: Änderungen an server.properties werden erst nach einem")} <b>{t("Neustart")}</b> {t("wirksam.")}</Notice>}
      {expert ? (
        <>
          <Card title="server.properties (Rohtext – Kommentare und unbekannte Einstellungen bleiben erhalten)" actions={<Button variant="primary" onClick={saveRaw}>{t("Speichern")}</Button>}>
            <textarea className={`${inputCls} h-[55vh] font-mono text-xs`} spellCheck={false} value={raw} onChange={(e) => setRaw(e.target.value)} />
          </Card>
          <Card title="Sicherungen">
            {(baks.data ?? []).slice(0, 15).map((b) => <div key={b.name} className="flex items-center justify-between py-1 text-sm"><span>{b.name} <span className="text-neutral-500">({dateTime(b.modified)})</span></span><Button onClick={() => restore(b.name)}>{t("Wiederherstellen")}</Button></div>)}
          </Card>
        </>
      ) : (
        <>
          <Tabs value={cat} onChange={setCat} tabs={data.categories.map((c) => ({ id: c.id, label: lang === "en" ? c.label_en : c.label }))} />
          <Card>
            <div className="grid gap-4 md:grid-cols-2">
              {fields.map((f) => (
                <Field key={f.key} label={f.key} hint={t(f.description) + (f.present ? "" : t(" (nicht in der Datei – Standard: {d})", { d: f.default || t("leer") }))}>
                  {f.kind === "bool" ? (
                    <select className={inputCls} value={vals[f.key]?.toLowerCase() === "true" ? "True" : "False"} onChange={(e) => set(f.key, e.target.value)}><option>True</option><option>False</option></select>
                  ) : f.kind === "enum" ? (
                    <select className={inputCls} value={vals[f.key] ?? ""} onChange={(e) => set(f.key, e.target.value)}>{f.options?.map((o) => <option key={o.value} value={o.value}>{t(o.label)}</option>)}</select>
                  ) : f.kind === "text" ? (
                    <textarea className={inputCls} rows={3} value={vals[f.key] ?? ""} onChange={(e) => set(f.key, e.target.value.replace(/\n/g, " "))} />
                  ) : (
                    <input className={inputCls} type={f.kind === "password" ? "password" : f.kind === "int" || f.kind === "float" ? "number" : "text"} step={f.kind === "float" ? "any" : undefined}
                      min={f.min} max={f.max} autoComplete="off" value={vals[f.key] ?? ""} onChange={(e) => set(f.key, e.target.value)} />
                  )}
                </Field>
              ))}
            </div>
            {cat === "advanced" && data.unknown.length > 0 && (
              <div className="mt-6">
                <h3 className="mb-2 text-sm font-semibold">{t("Weitere Einstellungen in der Datei (unbekannt, bleiben erhalten)")}</h3>
                <div className="grid gap-4 md:grid-cols-2">{data.unknown.map((u) => <Field key={u.key} label={u.key}><input className={inputCls} value={vals[u.key] ?? ""} onChange={(e) => set(u.key, e.target.value)} /></Field>)}</div>
              </div>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
