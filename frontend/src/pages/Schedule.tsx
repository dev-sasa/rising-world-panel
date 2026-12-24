import { useState } from "react";
import { api } from "../lib/api";
import { useApp, usePoll } from "../lib/app";
import { dateTime } from "../lib/format";
import { Badge, Button, Card, confirmAction, Empty, Field, inputCls, Modal, PageHeader, Table } from "../components/ui";

interface Task {
  id: number; name: string; type: string; kind: "once" | "recurring"; run_at: string | null; time_of_day: string | null; weekdays: number[];
  payload: { message?: string; command?: string }; enabled: number; next_run: number | null; last_run: number | null; last_status: string | null;
}
interface Run { id: number; started: number; status: string; message: string | null }
const TYPES: Record<string, string> = { restart: "Serverneustart", backup: "Backup erstellen", update_check: "Update prüfen", update_install: "Update installieren", message: "Servernachricht senden", command: "Konsolenbefehl ausführen" };
const DAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"];
const blank = { name: "", type: "restart", kind: "recurring", run_at: "", time_of_day: "04:00", weekdays: [0, 1, 2, 3, 4, 5, 6], text: "", enabled: true };

export default function Schedule() {
  const { t, fail, toast } = useApp();
  const { data, reload } = usePoll<{ tasks: Task[]; timezone: string }>("/tasks", 10000);
  const [form, setForm] = useState<(typeof blank & { id?: number }) | null>(null);
  const [runs, setRuns] = useState<{ task: Task; rows: Run[] } | null>(null);

  async function save() {
    if (!form) return;
    const body = {
      name: form.name, type: form.type, kind: form.kind, enabled: form.enabled,
      run_at: form.kind === "once" ? form.run_at : null, time_of_day: form.kind === "recurring" ? form.time_of_day : null, weekdays: form.kind === "recurring" ? form.weekdays : [],
      payload: form.type === "message" ? { message: form.text } : form.type === "command" ? { command: form.text } : {},
    };
    try { await api(form.id ? `/tasks/${form.id}` : "/tasks", { method: form.id ? "PUT" : "POST", body }); setForm(null); reload(); toast("ok", "Gespeichert"); } catch (e) { fail(e); }
  }
  async function runNow(task: Task) {
    if (!(await confirmAction(t("Aufgabe „{n}“ jetzt ausführen?", { n: task.name }), { danger: false }))) return;
    try { const r = await api<{ status: string; message: string }>(`/tasks/${task.id}/run`, { method: "POST" }); toast(r.status === "ok" ? "ok" : "err", `${r.status}: ${t(r.message)}`); reload(); } catch (e) { fail(e); }
  }
  if (!data) return null;
  return (
    <div className="space-y-3">
      <PageHeader title={t("Zeitplaner")}><Button variant="primary" onClick={() => setForm({ ...blank })}>{t("Neue Aufgabe")}</Button></PageHeader>
      <p className="text-xs text-neutral-500">{t("Zeitzone: {z}. Verpasste Ausführungen (Panel war aus) werden nicht nachgeholt.", { z: data.timezone })}</p>
      <Card>
        {data.tasks.length === 0 ? <Empty /> : (
          <Table head={["Name", "Typ", "Zeitplan", t("Nächste Ausführung"), "Letzter Lauf", ""]}>
            {data.tasks.map((k) => (
              <tr key={k.id}>
                <td className="px-2 py-2 font-medium">{k.name} {!k.enabled && <Badge>{t("aus")}</Badge>}</td><td className="px-2">{t(TYPES[k.type])}</td>
                <td className="px-2">{k.kind === "once" ? `Einmalig ${k.run_at?.replace("T", " ")}` : `${k.weekdays.map((d) => DAYS[d]).join(" ")} ${k.time_of_day}`}</td>
                <td className="px-2">{k.enabled ? dateTime(k.next_run, data.timezone) : "–"}</td>
                <td className="px-2">{dateTime(k.last_run, data.timezone)} {k.last_status && <Badge color={k.last_status === "ok" ? "green" : k.last_status === "skipped" ? "yellow" : "red"}>{k.last_status}</Badge>}</td>
                <td className="space-x-1 whitespace-nowrap px-2 text-right">
                  <Button onClick={() => runNow(k)}>{t("Jetzt")}</Button>
                  <Button onClick={async () => setRuns({ task: k, rows: await api<Run[]>(`/tasks/${k.id}/runs`) })}>{t("Verlauf")}</Button>
                  <Button onClick={() => setForm({ id: k.id, name: k.name, type: k.type, kind: k.kind, run_at: k.run_at ?? "", time_of_day: k.time_of_day ?? "04:00", weekdays: k.weekdays, text: k.payload.message ?? k.payload.command ?? "", enabled: !!k.enabled })}>{t("Bearbeiten")}</Button>
                  <Button variant="danger" onClick={async () => { if (await confirmAction(t("Aufgabe „{n}“ löschen?", { n: k.name }))) { await api(`/tasks/${k.id}`, { method: "DELETE" }).catch(fail); reload(); } }}>{t("Löschen")}</Button>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      {form && (
        <Modal title={form.id ? "Aufgabe bearbeiten" : "Neue Aufgabe"} onClose={() => setForm(null)}>
          <div className="space-y-3">
            <Field label="Name"><input className={inputCls} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="Aufgabe"><select className={inputCls} value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value })}>{Object.entries(TYPES).map(([k, v]) => <option key={k} value={k}>{t(v)}</option>)}</select></Field>
            {(form.type === "message" || form.type === "command") && <Field label={form.type === "message" ? "Nachricht" : "Konsolenbefehl"}><input className={inputCls} value={form.text} maxLength={300} onChange={(e) => setForm({ ...form, text: e.target.value })} /></Field>}
            <Field label="Ausführung"><select className={inputCls} value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}><option value="recurring">{t("Wiederkehrend")}</option><option value="once">{t("Einmalig")}</option></select></Field>
            {form.kind === "once" ? (
              <Field label="Zeitpunkt (Europe/Berlin)"><input type="datetime-local" className={inputCls} value={form.run_at} onChange={(e) => setForm({ ...form, run_at: e.target.value })} /></Field>
            ) : (
              <>
                <Field label={t("Uhrzeit")}><input type="time" className={inputCls} value={form.time_of_day} onChange={(e) => setForm({ ...form, time_of_day: e.target.value })} /></Field>
                <div className="flex flex-wrap gap-2">{DAYS.map((d, i) => <label key={d} className="flex items-center gap-1 text-sm"><input type="checkbox" checked={form.weekdays.includes(i)} onChange={(e) => setForm({ ...form, weekdays: e.target.checked ? [...form.weekdays, i] : form.weekdays.filter((x) => x !== i) })} />{d}</label>)}</div>
              </>
            )}
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} />{t("Aktiv")}</label>
            <div className="flex justify-end"><Button variant="primary" onClick={save}>{t("Speichern")}</Button></div>
          </div>
        </Modal>
      )}
      {runs && (
        <Modal title={t("Verlauf: {n}", { n: runs.task.name })} onClose={() => setRuns(null)} wide>
          {runs.rows.length === 0 ? <Empty /> : <Table head={["Start", "Status", "Meldung"]}>{runs.rows.map((r) => <tr key={r.id}><td className="px-2 py-1.5">{dateTime(r.started, data.timezone)}</td><td className="px-2"><Badge color={r.status === "ok" ? "green" : r.status === "skipped" ? "yellow" : "red"}>{r.status}</Badge></td><td className="px-2">{r.message}</td></tr>)}</Table>}
        </Modal>
      )}
    </div>
  );
}
