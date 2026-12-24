import { useEffect, useState } from "react";
import { api, hasRole, Role } from "../lib/api";
import { useApp, usePoll } from "../lib/app";
import { dateTime } from "../lib/format";
import { Badge, Button, Card, confirmAction, Field, inputCls, Modal, Notice, PageHeader, Table } from "../components/ui";

const ROLES: [Role, string][] = [["owner", "Besitzer"], ["admin", "Administrator"], ["moderator", "Moderator"], ["observer", "Beobachter"]];

interface U { id: number; username: string; role: Role; disabled: boolean; totp_enabled: boolean; discord_name?: string | null; last_login: number | null }

export function UsersPage() {
  const { t, fail, toast } = useApp();
  const { data, reload } = usePoll<U[]>("/users");
  const [nu, setNu] = useState<{ username: string; password: string; role: Role } | null>(null);
  const act = async (fn: () => Promise<unknown>, ok: string) => { try { await fn(); toast("ok", ok); reload(); } catch (e) { fail(e); } };
  return (
    <div className="space-y-3">
      <PageHeader title={t("Benutzer")}><Button variant="primary" onClick={() => setNu({ username: "", password: "", role: "observer" })}>{t("Neuer Benutzer")}</Button></PageHeader>
      <Card>
        <Table head={["Benutzer", t("Rolle"), "2FA", "Discord", "Letzte Anmeldung", ""]}>
          {(data ?? []).map((u) => (
            <tr key={u.id}>
              <td className="px-2 py-2 font-medium">{u.username} {u.disabled && <Badge color="red">{t("gesperrt")}</Badge>}</td>
              <td className="px-2"><select className={`${inputCls} w-auto`} value={u.role} onChange={(e) => act(() => api(`/users/${u.id}`, { method: "PATCH", body: { role: e.target.value } }), "Rolle geändert")}>{ROLES.map(([r, l]) => <option key={r} value={r}>{l}</option>)}</select></td>
              <td className="px-2">{u.totp_enabled ? <Badge color="green">{t("an")}</Badge> : "–"}</td><td className="px-2">{u.discord_name ?? "–"}</td><td className="px-2">{dateTime(u.last_login)}</td>
              <td className="space-x-1 whitespace-nowrap px-2 text-right">
                <Button onClick={() => act(() => api(`/users/${u.id}`, { method: "PATCH", body: { disabled: !u.disabled } }), u.disabled ? "Entsperrt" : "Gesperrt")}>{u.disabled ? t("Entsperren") : t("Sperren")}</Button>
                {u.discord_name && <Button onClick={() => act(() => api(`/users/${u.id}`, { method: "PATCH", body: { unlink_discord: true } }), t("Discord getrennt"))}>{t("Discord trennen")}</Button>}
                {u.totp_enabled && <Button onClick={() => act(() => api(`/users/${u.id}`, { method: "PATCH", body: { reset_2fa: true } }), "2FA zurückgesetzt")}>{t("2FA zurücksetzen")}</Button>}
                <Button onClick={async () => { const p = prompt(t("Neues Passwort für {u} (min. 12 Zeichen)", { u: u.username })); if (p) act(() => api(`/users/${u.id}`, { method: "PATCH", body: { password: p } }), "Passwort gesetzt"); }}>{t("Passwort")}</Button>
                <Button variant="danger" onClick={async () => { if (await confirmAction(t("Benutzer {u} löschen?", { u: u.username }))) act(() => api(`/users/${u.id}`, { method: "DELETE" }), "Gelöscht"); }}>{t("Löschen")}</Button>
              </td>
            </tr>
          ))}
        </Table>
      </Card>
      {nu && (
        <Modal title="Neuer Benutzer" onClose={() => setNu(null)}>
          <div className="space-y-3">
            <Field label={t("Benutzername")}><input className={inputCls} value={nu.username} onChange={(e) => setNu({ ...nu, username: e.target.value })} /></Field>
            <Field label={t("Passwort")} hint="Mindestens 12 Zeichen"><input type="password" className={inputCls} value={nu.password} onChange={(e) => setNu({ ...nu, password: e.target.value })} autoComplete="new-password" /></Field>
            <Field label={t("Rolle")}><select className={inputCls} value={nu.role} onChange={(e) => setNu({ ...nu, role: e.target.value as Role })}>{ROLES.map(([r, l]) => <option key={r} value={r}>{l}</option>)}</select></Field>
            <div className="flex justify-end"><Button variant="primary" onClick={() => act(async () => { await api("/users", { body: nu }); setNu(null); }, "Benutzer angelegt")}>{t("Erstellen")}</Button></div>
          </div>
        </Modal>
      )}
    </div>
  );
}

export function AuditPage() {
  const { t } = useApp();
  const { data } = usePoll<{ items: { id: number; ts: number; user: string | null; ip: string | null; action: string; target: string; detail: string; ok: number }[] }>("/audit", 10000);
  return (
    <div className="space-y-3">
      <PageHeader title={t("Protokoll")} />
      <Card>
        <Table head={["Zeit", "Benutzer", "IP", "Aktion", "Ziel", "Details", ""]}>
          {(data?.items ?? []).map((a) => (
            <tr key={a.id}><td className="whitespace-nowrap px-2 py-1.5">{dateTime(a.ts)}</td><td className="px-2">{a.user}</td><td className="px-2 font-mono text-xs">{a.ip}</td><td className="px-2">{a.action}</td><td className="max-w-xs truncate px-2">{a.target}</td><td className="max-w-xs truncate px-2 text-neutral-500">{a.detail}</td><td className="px-2">{a.ok ? "" : <Badge color="red">{t("fehlgeschlagen")}</Badge>}</td></tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}

interface Settings { values: Record<string, unknown>; specs: { key: string; kind: string; group: string; options: string[] | null }[]; env: { port: number; host: string; data_dir: string } }
const GROUPS: Record<string, string> = { paths: "Pfade", server: "Server & Ports", commands: "Konsolenbefehle & Log-Muster", backup: "Backups", update: "Updates (SteamCMD)", misc: "Sonstiges" };
const HINTS: Record<string, string> = {
  cmd_say: "Vorlage, Platzhalter {message}. NICHT offiziell dokumentiert – in der Konsole mit 'help' prüfen.",
  cmd_kick: "Vorlage, Platzhalter {target} {reason}. NICHT offiziell dokumentiert.", cmd_pm: "Vorlage, Platzhalter {target} {message}. NICHT offiziell dokumentiert.",
  log_regex_auth: "Regex mit Gruppen name und uid (Auth-Anfrage).", log_regex_authok: "Regex mit Gruppen cid und uid (Anmeldung bestätigt).", log_regex_connect: "Regex mit Gruppen name und cid.", log_regex_leave: "Regex mit Gruppe uid (Austritt).",
  steam_branch: "Leer = öffentlicher Standardzweig. Für die Unity-Beta ggf. 'unity' eintragen.", backup_mode: "stop = Server wird für Backups gestoppt (konsistent) · live = unsicher · skip = nur bei gestopptem Server",
  file_roots: "Eine absolute Pfadangabe pro Zeile – nur diese Verzeichnisse sind im Dateimanager sichtbar.", moderator_commands: "Ein Befehl pro Zeile – nur diese darf ein Moderator senden.",
  read_game_db: "Liest Spielzeit und bekannte Spieler schreibgeschützt aus Worlds/<Welt>/Player.db (höchstens alle 5 Minuten). Aus = Spielzeit nur aus den Logs.",
  steam_avatars: "Zeigt Steam-Profilbilder in der Spielerliste. Dafür ruft das Panel öffentliche Steam-Profile ab (nur SteamID64 wird übertragen). Ausschalten = keine Verbindung zu Steam.",
  shutdown_command: "Konsolenbefehl für das kontrollierte Herunterfahren.", ld_library_path: "Wird beim Start als LD_LIBRARY_PATH gesetzt.",
};

export function SettingsPage() {
  const { t, me, fail, toast } = useApp();
  const { data, reload } = usePoll<Settings>("/settings");
  const [v, setV] = useState<Record<string, unknown>>({});
  useEffect(() => { if (data) setV(data.values); }, [data]);
  const owner = hasRole(me?.role, "owner");
  if (!data) return null;
  async function save() {
    try { await api("/settings", { method: "PUT", body: { values: v } }); toast("ok", "Einstellungen gespeichert"); reload(); } catch (e) { fail(e); }
  }
  return (
    <div className="space-y-3">
      <PageHeader title={t("Einstellungen")}>{owner && <Button variant="primary" onClick={save}>{t("Speichern")}</Button>}</PageHeader>
      {!owner && <Notice>{t("Nur der Besitzer darf Einstellungen ändern.")}</Notice>}
      <Notice>{t("Panel-Port ({p}) und Bind-Adresse ({h}) werden in der", { p: data.env.port, h: data.env.host })} <code>.env</code> {t("gesetzt. Daten:")} <code>{data.env.data_dir}</code></Notice>
      {Object.entries(GROUPS).map(([g, label]) => (
        <Card key={g} title={label}>
          <div className="grid gap-4 md:grid-cols-2">
            {data.specs.filter((s) => s.group === g).map((s) => {
              const val = v[s.key];
              const set = (x: unknown) => setV({ ...v, [s.key]: x });
              return (
                <Field key={s.key} label={s.key} hint={HINTS[s.key]}>
                  {s.kind === "bool" ? <select disabled={!owner} className={inputCls} value={String(val)} onChange={(e) => set(e.target.value === "true")}><option value="true">{t("Ja")}</option><option value="false">{t("Nein")}</option></select>
                    : s.kind === "enum" ? <select disabled={!owner} className={inputCls} value={String(val)} onChange={(e) => set(e.target.value)}>{s.options?.map((o) => <option key={o}>{o}</option>)}</select>
                    : s.kind === "pathlist" || s.kind === "list" ? <textarea disabled={!owner} className={`${inputCls} font-mono text-xs`} rows={3} value={(val as string[] | undefined)?.join("\n") ?? ""} onChange={(e) => set(e.target.value.split("\n").map((x) => x.trim()).filter(Boolean))} />
                    : s.kind === "int" ? <input disabled={!owner} type="number" className={inputCls} value={Number(val)} onChange={(e) => set(parseInt(e.target.value || "0", 10))} />
                    : <input disabled={!owner} className={inputCls} value={String(val ?? "")} onChange={(e) => set(e.target.value)} />}
                </Field>
              );
            })}
          </div>
        </Card>
      ))}
    </div>
  );
}

export function AccountPage() {
  const { t, me, setMe, fail, toast } = useApp();
  const [pw, setPw] = useState({ current_password: "", new_password: "" });
  const [setup, setSetup] = useState<{ secret: string; uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [dpw, setDpw] = useState("");
  if (!me) return null;
  return (
    <div className="space-y-3">
      <PageHeader title={t("Konto")} />
      <Card title={t("Passwort ändern")}>
        <form className="grid max-w-md gap-3" onSubmit={async (e) => { e.preventDefault(); try { await api("/auth/password", { body: pw }); toast("ok", "Passwort geändert – bitte neu anmelden"); setMe(null); } catch (x) { fail(x); } }}>
          <Field label="Aktuelles Passwort"><input type="password" className={inputCls} value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} autoComplete="current-password" /></Field>
          <Field label="Neues Passwort" hint="Mindestens 12 Zeichen. Alle Sitzungen werden beendet."><input type="password" className={inputCls} value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} autoComplete="new-password" /></Field>
          <Button variant="primary" type="submit">{t("Speichern")}</Button>
        </form>
      </Card>
      <Card title="Discord">
        {me.discord_name ? (
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <Badge color="green">{t("Verknüpft")}</Badge><span>{me.discord_name}</span>
            <Button onClick={async () => { try { await api("/auth/discord/unlink", { method: "POST" }); setMe({ ...me, discord_name: null }); toast("ok", t("Verknüpfung entfernt")); } catch (x) { fail(x); } }}>{t("Verknüpfung entfernen")}</Button>
          </div>
        ) : me.discord_available ? (
          <div className="space-y-2 text-sm">
            <p>{t("Verknüpfe dein Discord-Konto, um dich künftig mit einem Klick anzumelden. Deine Rechte bleiben die dieses Panel-Kontos.")}</p>
            <a href="/api/auth/discord/link"><Button variant="primary">{t("Mit Discord verknüpfen")}</Button></a>
          </div>
        ) : <p className="text-sm text-neutral-500">{t("Die Discord-Anmeldung ist nicht eingerichtet (RWP_DISCORD_CLIENT_ID/-SECRET in der .env, siehe README).")}</p>}
      </Card>
      <Card title={t("Zwei-Faktor-Authentifizierung")}>
        {me.totp_enabled ? (
          <div className="grid max-w-md gap-3">
            <Badge color="green">{t("Aktiviert")}</Badge>
            <Field label="Passwort"><input type="password" className={inputCls} value={dpw} onChange={(e) => setDpw(e.target.value)} /></Field>
            <Field label="Aktueller Code"><input className={inputCls} value={code} onChange={(e) => setCode(e.target.value)} maxLength={6} /></Field>
            <Button variant="danger" onClick={async () => { try { await api("/auth/2fa/disable", { body: { code, password: dpw } }); setMe({ ...me, totp_enabled: false }); toast("ok", "2FA deaktiviert"); } catch (x) { fail(x); } }}>{t("Deaktivieren")}</Button>
          </div>
        ) : setup ? (
          <div className="grid max-w-md gap-3 text-sm">
            <p>{t("Schlüssel in einer Authenticator-App (z. B. Aegis, 2FAS, Google Authenticator) manuell eintragen:")}</p>
            <code className="break-all rounded bg-neutral-200 p-2 dark:bg-neutral-800">{setup.secret}</code>
            <p className="break-all text-xs text-neutral-500">{setup.uri}</p>
            <Field label="6-stelliger Code zur Bestätigung"><input className={inputCls} value={code} onChange={(e) => setCode(e.target.value)} maxLength={6} inputMode="numeric" /></Field>
            <Button variant="primary" onClick={async () => { try { await api("/auth/2fa/enable", { body: { code } }); setMe({ ...me, totp_enabled: true }); setSetup(null); setCode(""); toast("ok", "2FA aktiviert"); } catch (x) { fail(x); } }}>{t("Aktivieren")}</Button>
          </div>
        ) : <Button onClick={async () => { try { setSetup(await api("/auth/2fa/setup", { method: "POST" })); } catch (x) { fail(x); } }}>{t("2FA einrichten")}</Button>}
      </Card>
    </div>
  );
}
