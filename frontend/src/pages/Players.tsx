import { useState } from "react";
import { api, hasRole } from "../lib/api";
import { useApp, usePoll } from "../lib/app";
import { dateTime, duration } from "../lib/format";
import { Badge, Button, Card, confirmAction, Empty, inputCls, Modal, Notice, PageHeader, Table, Tabs } from "../components/ui";

interface Player { uid: string; name: string; online: boolean; is_admin: boolean; connected_seconds: number | null; last_login: number | null; last_seen: number | null; total_seconds: number }
interface ListInfo { entries: string[]; exists: boolean; enabled: boolean; path: string }

function Avatar({ uid, name }: { uid: string; name: string }) {
  const [failed, setFailed] = useState(false);
  if (failed || !/^\d{17}$/.test(uid)) {
    return <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-neutral-200 text-xs font-semibold uppercase text-neutral-600 dark:bg-neutral-800 dark:text-neutral-300">{(name || "?").trim().charAt(0)}</span>;
  }
  return <img src={`/api/players/${uid}/avatar`} alt="" loading="lazy" className="h-8 w-8 shrink-0 rounded-full object-cover" onError={() => setFailed(true)} />;
}

function ListEditor({ which, canEdit }: { which: "whitelist" | "blacklist"; canEdit: boolean }) {
  const { data, reload } = usePoll<ListInfo>(`/players/lists/${which}`);
  const { t, fail, toast } = useApp();
  const [entry, setEntry] = useState("");
  async function add() {
    try { await api(`/players/lists/${which}`, { body: { entry } }); setEntry(""); reload(); } catch (e) { fail(e); }
  }
  async function remove(e: string) {
    try { await api(`/players/lists/${which}?entry=${encodeURIComponent(e)}`, { method: "DELETE" }); reload(); toast("ok", "Entfernt"); } catch (x) { fail(x); }
  }
  if (!data) return null;
  return (
    <Card title={which === "whitelist" ? "Whitelist" : "Blacklist"}>
      {!data.enabled && <Notice kind="warn">{which === "whitelist" ? "Server_UseWhitelist" : "Server_UseBlacklist"} ist deaktiviert – die Liste wirkt erst nach Aktivierung unter Konfiguration → Sicherheit (und Neustart).</Notice>}
      <p className="my-2 text-xs text-neutral-500">Datei: {data.path}</p>
      {canEdit && (
        <form className="mb-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); add(); }}>
          <input className={inputCls} placeholder={t("UID (SteamID64) oder Name")} value={entry} onChange={(e) => setEntry(e.target.value)} maxLength={100} />
          <Button variant="primary" type="submit" disabled={!entry.trim()}>{t("Hinzufügen")}</Button>
        </form>
      )}
      {data.entries.length === 0 ? <Empty /> : (
        <ul className="divide-y divide-neutral-200 dark:divide-neutral-800">
          {data.entries.map((e) => (
            <li key={e} className="flex items-center justify-between py-1.5 text-sm"><span className="font-mono">{e}</span>
              {canEdit && <Button variant="ghost" onClick={async () => { if (await confirmAction(t("„{x}“ entfernen?", { x: e }))) remove(e); }}>{t("Entfernen")}</Button>}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export default function Players() {
  const { t, me, fail, toast } = useApp();
  const { data, reload } = usePoll<{ players: Player[]; notes: string[] }>("/players", 5000);
  const [tab, setTab] = useState<"players" | "whitelist" | "blacklist" | "groups">("players");
  const [msg, setMsg] = useState<{ target?: Player; text: string } | null>(null);
  const mod = hasRole(me?.role, "moderator");
  const admin = hasRole(me?.role, "admin");
  const groups = usePoll<{ message: string }>(tab === "groups" ? "/players/groups" : null);

  async function call(path: string, body: object, ok: string) {
    try {
      const r = await api<{ warnings?: string[]; restart_required?: boolean }>(path, { body });
      toast("ok", ok + (r.restart_required ? " – Neustart erforderlich" : ""));
      r.warnings?.forEach((w) => toast("info", w));
      reload();
    } catch (e) { fail(e); }
  }
  async function kick(p: Player) {
    if (await confirmAction(t("{n} vom Server werfen?", { n: p.name }))) call("/players/kick", { uid: p.uid, name: p.name }, "Spieler gekickt");
  }
  async function ban(p: Player) {
    if (await confirmAction(t("{n} ({u}) bannen? Der Eintrag wird in die Blacklist geschrieben.", { n: p.name, u: p.uid }))) call("/players/ban", { uid: p.uid, name: p.name }, "Spieler gebannt");
  }
  async function admin_(p: Player) {
    const grant = !p.is_admin;
    if (await confirmAction(grant ? t("Administratorrechte vergeben an {n}?", { n: p.name }) : t("Administratorrechte entziehen von {n}?", { n: p.name }), { danger: !grant }))
      call(`/players/admin/${grant ? "grant" : "revoke"}`, { uid: p.uid }, grant ? "Admin vergeben" : "Admin entzogen");
  }

  return (
    <div className="space-y-3">
      <PageHeader title={t("Spieler")}>
        {mod && <Button onClick={() => setMsg({ text: "" })}>{t("Servernachricht")}</Button>}
      </PageHeader>
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "players", label: "Spieler" }, ...(mod ? [{ id: "whitelist" as const, label: "Whitelist" }, { id: "blacklist" as const, label: "Blacklist" }] : []), { id: "groups", label: t("Berechtigungsgruppen") }]} />
      {tab === "players" && (
        <>
          {data?.notes.map((n) => <Notice key={n}>{t(n)}</Notice>)}
          <Card>
            {!data || data.players.length === 0 ? <Empty>{t("Noch keine Spieler erfasst. Beitritte werden aus der Serverkonsole erkannt.")}</Empty> : (
              <Table head={["Name", "SteamID64 / UID", "Status", "Verbunden seit", "Letzte Anmeldung", "Spielzeit", ""]}>
                {data.players.map((p) => (
                  <tr key={p.uid}>
                    <td className="px-2 py-2 font-medium"><span className="flex items-center gap-2"><Avatar uid={p.uid} name={p.name} />{p.name} {p.is_admin && <Badge color="blue">{t("Admin")}</Badge>}</span></td>
                    <td className="px-2 font-mono text-xs">{p.uid}</td>
                    <td className="px-2"><Badge color={p.online ? "green" : "gray"}>{p.online ? "Online" : "Offline"}</Badge></td>
                    <td className="px-2">{p.online ? duration(p.connected_seconds) : "–"}</td>
                    <td className="px-2">{dateTime(p.last_login)}</td>
                    <td className="px-2">{duration(p.total_seconds)}</td>
                    <td className="px-2">
                      <div className="ml-auto grid w-max grid-cols-[6.5rem_5rem_5rem_6rem_8.5rem] gap-1">
                        {mod && p.online ? <Button className="w-full justify-center" onClick={() => setMsg({ target: p, text: "" })}>{t("Nachricht")}</Button> : <span />}
                        {mod && p.online ? <Button className="w-full justify-center" onClick={() => kick(p)}>{t("Kicken")}</Button> : <span />}
                        {mod ? <Button className="w-full justify-center" variant="danger" onClick={() => ban(p)}>{t("Bannen")}</Button> : <span />}
                        {mod ? <Button className="w-full justify-center" onClick={() => call("/players/unban", { uid: p.uid }, "Entbannt")}>{t("Entbannen")}</Button> : <span />}
                        {admin ? <Button className="w-full justify-center" onClick={() => admin_(p)}>{p.is_admin ? t("Admin entziehen") : t("Admin vergeben")}</Button> : <span />}
                      </div>
                    </td>
                  </tr>
                ))}
              </Table>
            )}
          </Card>
        </>
      )}
      {tab === "whitelist" && <ListEditor which="whitelist" canEdit={mod} />}
      {tab === "blacklist" && <ListEditor which="blacklist" canEdit={mod} />}
      {tab === "groups" && <Card title={t("Berechtigungsgruppen")}><Notice kind="warn"><b>{t("Nicht unterstützt")}:</b> {groups.data?.message}</Notice></Card>}
      {msg && (
        <Modal title={msg.target ? t("Nachricht an {n}", { n: msg.target.name }) : t("Servernachricht an alle")} onClose={() => setMsg(null)}>
          <textarea className={inputCls} rows={3} maxLength={300} value={msg.text} onChange={(e) => setMsg({ ...msg, text: e.target.value })} />
          <div className="mt-3 flex justify-end"><Button variant="primary" disabled={!msg.text.trim()} onClick={async () => { await call("/players/message", { uid: msg.target?.uid, name: msg.target?.name, message: msg.text }, "Nachricht gesendet"); setMsg(null); }}>{t("Senden")}</Button></div>
        </Modal>
      )}
    </div>
  );
}
