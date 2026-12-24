import { ComponentType, FormEvent, ReactNode, useEffect, useState } from "react";
import {
  Activity, Archive, CalendarClock, Download, FolderOpen, Gauge, Globe2, History, Languages, LogOut, LogIn, Menu, Moon, PanelLeftClose, PanelLeftOpen, Puzzle, Settings as Cog,
  SlidersHorizontal, Sun, Terminal, UserCircle, Users, UsersRound, X,
} from "lucide-react";
import { api, ApiError, hasRole, Role } from "./lib/api";
import { Me, useApp } from "./lib/app";
import { Button, Card, ConfirmHost, cx, Field, inputCls, Notice } from "./components/ui";
import Dashboard from "./pages/Dashboard";
import Console from "./pages/Console";
import Players from "./pages/Players";
import Config from "./pages/Config";
import Worlds from "./pages/Worlds";
import Backups from "./pages/Backups";
import Updates from "./pages/Updates";
import Schedule from "./pages/Schedule";
import Files from "./pages/Files";
import Plugins from "./pages/Plugins";
import { UsersPage, AuditPage, SettingsPage, AccountPage } from "./pages/Admin";

interface NavItem {
  id: string;
  label: string;
  icon: ComponentType<{ className?: string }>;
  min: Role;
  page: ComponentType;
}

const NAV: NavItem[] = [
  { id: "dashboard", label: "Dashboard", icon: Gauge, min: "observer", page: Dashboard },
  { id: "console", label: "Konsole", icon: Terminal, min: "observer", page: Console },
  { id: "players", label: "Spieler", icon: UsersRound, min: "observer", page: Players },
  { id: "config", label: "Konfiguration", icon: SlidersHorizontal, min: "admin", page: Config },
  { id: "worlds", label: "Welten", icon: Globe2, min: "observer", page: Worlds },
  { id: "backups", label: "Backups", icon: Archive, min: "admin", page: Backups },
  { id: "updates", label: "Updates", icon: Download, min: "admin", page: Updates },
  { id: "schedule", label: "Zeitplaner", icon: CalendarClock, min: "admin", page: Schedule },
  { id: "files", label: "Dateien", icon: FolderOpen, min: "admin", page: Files },
  { id: "plugins", label: "Plugins", icon: Puzzle, min: "admin", page: Plugins },
  { id: "users", label: "Benutzer", icon: Users, min: "owner", page: UsersPage },
  { id: "audit", label: "Protokoll", icon: History, min: "admin", page: AuditPage },
  { id: "settings", label: "Einstellungen", icon: Cog, min: "admin", page: SettingsPage },
  { id: "account", label: "Konto", icon: UserCircle, min: "observer", page: AccountPage },
];

function useHash() {
  const [h, setH] = useState(window.location.hash.slice(1) || "dashboard");
  useEffect(() => {
    const f = () => setH(window.location.hash.slice(1) || "dashboard");
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);
  return h;
}

const DISCORD_MSG: Record<string, string> = {
  unlinked: "Dieses Discord-Konto ist mit keinem Panel-Konto verknüpft. Melde dich mit Benutzername und Passwort an und verknüpfe es unter „Konto“.",
  disabled: "Dieses Panel-Konto ist gesperrt.",
  state: "Die Discord-Anmeldung ist abgelaufen oder ungültig. Bitte erneut versuchen.",
  failed: "Die Discord-Anmeldung ist fehlgeschlagen. Bitte erneut versuchen.",
  cancelled: "Die Discord-Anmeldung wurde abgebrochen.",
  conflict: "Dieses Discord-Konto ist bereits mit einem anderen Panel-Konto verknüpft.",
};

function readDiscordResult(): string | null {
  const code = new URLSearchParams(window.location.search).get("discord");
  if (code) window.history.replaceState(null, "", window.location.pathname + window.location.hash);
  return code;
}

function Tip({ text, align = "center", children }: { text: string; align?: "center" | "start" | "end"; children: ReactNode }) {
  const pos = align === "start" ? "left-0" : align === "end" ? "right-0" : "left-1/2 -translate-x-1/2";
  return (
    <span className="group relative inline-flex">
      {children}
      <span role="tooltip" className={cx("pointer-events-none absolute top-full z-50 mt-2 hidden whitespace-nowrap rounded-md border border-neutral-700 bg-neutral-800 px-2.5 py-1 text-xs font-medium text-neutral-100 shadow-lg group-hover:block group-has-[:focus-visible]:block", pos)}>
        {text}
      </span>
    </span>
  );
}

function MyAvatar({ me }: { me: Me }) {
  const [broken, setBroken] = useState(false);
  useEffect(() => setBroken(false), [me.avatar]);
  if (me.avatar && !broken) {
    return <img src={`/api/auth/avatar?v=${me.avatar}`} alt="" onError={() => setBroken(true)} className="h-7 w-7 rounded-full object-cover" />;
  }
  return <span className="flex h-7 w-7 items-center justify-center rounded-full bg-accent/20 text-xs font-bold uppercase text-accent">{me.username.slice(0, 1)}</span>;
}

function Credit({ className = "", version }: { className?: string; version?: string }) {
  return (
    <p className={cx("text-center text-xs", className)}>
      <a href="https://sasa-dev.de" target="_blank" rel="noopener noreferrer" className="text-neutral-500 hover:underline">
        Made by <span className="font-medium text-accent">Sasa</span>
      </a>
      {version && <span className="text-neutral-500"> · v{version}</span>}
    </p>
  );
}

function Login({ notice }: { notice: string | null }) {
  const { setMe, t, fail } = useApp();
  const [discord, setDiscord] = useState(false);
  useEffect(() => { api<{ discord: boolean }>("/auth/config").then((c) => setDiscord(c.discord)).catch(() => 0); }, []);
  const [u, setU] = useState("");
  const [p, setP] = useState("");
  const [code, setCode] = useState("");
  const [need2fa, setNeed2fa] = useState(false);
  const [err, setErr] = useState(notice && DISCORD_MSG[notice] ? t(DISCORD_MSG[notice]) : "");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr("");
    try {
      setMe(await api<Me>("/auth/login", { body: { username: u, password: p, totp: code || undefined } }));
    } catch (ex) {
      if (ex instanceof ApiError && ex.headers.get("X-2FA-Required")) setNeed2fa(true);
      else if (ex instanceof ApiError) setErr(t(ex.message));
      else fail(ex);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4 p-4">
      <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-xl border border-neutral-800 bg-white p-6 shadow-xl dark:bg-neutral-900">
        <div className="flex items-center gap-2 text-xl font-bold">
          <Activity className="h-6 w-6 text-accent" /> Rising World Manager
        </div>
        {err && <Notice kind="error">{err}</Notice>}
        <Field label={t("Benutzername")}>
          <input className={inputCls} value={u} onChange={(e) => setU(e.target.value)} autoComplete="username" autoFocus required />
        </Field>
        <Field label={t("Passwort")}>
          <input className={inputCls} type="password" value={p} onChange={(e) => setP(e.target.value)} autoComplete="current-password" required />
        </Field>
        {need2fa && (
          <Field label={t("Zwei-Faktor-Code")}>
            <input className={inputCls} value={code} onChange={(e) => setCode(e.target.value)} inputMode="numeric" autoComplete="one-time-code" maxLength={6} autoFocus />
          </Field>
        )}
        <Button variant="primary" className="w-full justify-center" busy={busy} type="submit">{t("Anmelden")}</Button>
        {discord && (
          <>
            <div className="flex items-center gap-2 text-xs text-neutral-500"><span className="h-px flex-1 bg-neutral-700" />{t("oder")}<span className="h-px flex-1 bg-neutral-700" /></div>
            <a href="/api/auth/discord/login" className="flex w-full items-center justify-center gap-2 rounded-md bg-[#5865F2] px-3 py-1.5 text-sm font-medium text-white hover:bg-[#4752c4]">
              <LogIn className="h-4 w-4" />
              {t("Mit Discord anmelden")}
            </a>
          </>
        )}
      </form>
      <Credit />
    </div>
  );
}

export default function App() {
  const { me, setMe, t, lang, setLang, dark, toggleDark, toasts, jobs, dismissJob, toast } = useApp();
  const [dmsg] = useState(readDiscordResult);
  const [ready, setReady] = useState(false);
  const [open, setOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("rwp_sidebar") === "collapsed");  // nur Desktop (ab lg)
  const toggleSidebar = () => setCollapsed((c) => { localStorage.setItem("rwp_sidebar", c ? "open" : "collapsed"); return !c; });
  const route = useHash();

  useEffect(() => {
    api<Me>("/auth/me").then(setMe).catch(() => setMe(null)).finally(() => setReady(true));
  }, [setMe]);

  useEffect(() => {
    if (me && dmsg === "linked") toast("ok", t("Discord-Konto verknüpft."));
    if (me && dmsg && DISCORD_MSG[dmsg] && dmsg !== "unlinked") toast("err", t(DISCORD_MSG[dmsg]));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [me?.username]);

  if (!ready) return null;
  const shell = (body: JSX.Element) => (
    <>
      {body}
      <ConfirmHost />
      <div className="fixed bottom-4 right-4 z-[60] flex w-80 max-w-[calc(100vw-2rem)] flex-col gap-2">
        {toasts.map((x) => (
          <div key={x.id} className={cx("rounded-md border px-3 py-2 text-sm shadow-lg", x.kind === "err" ? "border-red-500 bg-red-950 text-red-100" : "border-green-600 bg-neutral-900 text-neutral-100")}>
            {t(x.text)}
          </div>
        ))}
      </div>
    </>
  );
  if (!me) return shell(<Login notice={dmsg} />);

  const items = NAV.filter((n) => hasRole(me.role, n.min));
  const current = items.find((n) => n.id === route) ?? items[0];
  const Page = current.page;

  return shell(
    <div className="flex min-h-screen overflow-x-clip">
      <aside className={cx("fixed inset-y-0 left-0 z-40 w-60 transform border-r border-neutral-800 bg-neutral-100 p-3 transition-all dark:bg-neutral-900 lg:static lg:translate-x-0", collapsed ? "lg:w-16 lg:px-2" : "lg:w-60", open ? "translate-x-0" : "-translate-x-full")}>
        <div className={cx("mb-4 flex items-center gap-2 px-2 text-lg font-bold", collapsed && "lg:justify-center lg:px-0")}>
          <Activity className="h-5 w-5 shrink-0 text-accent" /> <span className={cx(collapsed && "lg:hidden")}>RW Manager</span>
          <button className="ml-auto lg:hidden" onClick={() => setOpen(false)} aria-label={t("Menü schließen")}><X className="h-5 w-5" /></button>
        </div>
        <nav className="space-y-1">
          {items.map((n) => (
            <a key={n.id} href={`#${n.id}`} onClick={() => setOpen(false)} aria-label={t(n.label)}
              className={cx("group relative flex items-center gap-2 rounded-md px-3 py-2 text-sm", collapsed && "lg:justify-center lg:px-0", n.id === current.id ? "bg-accent/15 text-accent" : "hover:bg-neutral-200 dark:hover:bg-neutral-800")}>
              <n.icon className="h-4 w-4 shrink-0" /> <span className={cx(collapsed && "lg:hidden")}>{t(n.label)}</span>
              {collapsed && (
                <span role="tooltip" className="pointer-events-none absolute left-full top-1/2 z-50 ml-3 hidden -translate-y-1/2 whitespace-nowrap rounded-md border border-neutral-700 bg-neutral-800 px-2.5 py-1 text-xs font-medium text-neutral-100 shadow-lg lg:group-hover:block lg:group-focus-visible:block">
                  {t(n.label)}
                </span>
              )}
            </a>
          ))}
        </nav>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-2 border-b border-neutral-200 px-4 py-2 dark:border-neutral-800">
          <button className="lg:hidden" onClick={() => setOpen(true)} aria-label={t("Menü öffnen")}><Menu className="h-5 w-5" /></button>
          <span className="hidden lg:block"><Tip text={collapsed ? t("Menü ausklappen") : t("Menü einklappen")} align="start">
          <button className="rounded-md p-1 text-neutral-500 hover:bg-neutral-200 hover:text-accent dark:hover:bg-neutral-800" onClick={toggleSidebar}
            aria-label={collapsed ? t("Menü ausklappen") : t("Menü einklappen")}>
            {collapsed ? <PanelLeftOpen className="h-5 w-5" /> : <PanelLeftClose className="h-5 w-5" />}
          </button>
          </Tip></span>
          <div className="ml-auto flex items-center gap-1 rounded-full border border-neutral-200 bg-neutral-100/60 p-1 pl-1.5 dark:border-neutral-800 dark:bg-neutral-900/60">
            <Tip text={t("Mein Konto")} align="start"><a href="#account" aria-label={t("Mein Konto")} className="flex items-center gap-2 rounded-full py-0.5 pl-0.5 pr-2 hover:bg-neutral-200 dark:hover:bg-neutral-800">
              <MyAvatar me={me} />
              <span className="hidden flex-col leading-tight sm:flex">
                <span className="max-w-[10rem] truncate text-sm font-medium">{me.username}</span>
                <span className="text-[11px] text-neutral-500">{t(({ owner: "Besitzer", admin: "Administrator", moderator: "Moderator", observer: "Beobachter" } as Record<string, string>)[me.role])}</span>
              </span>
            </a></Tip>
            <span className="h-5 w-px bg-neutral-300 dark:bg-neutral-700" />
            <Tip text={t("Sprache")} align="end"><button className="flex h-8 items-center gap-1 rounded-full px-2 text-xs font-semibold text-neutral-500 hover:bg-neutral-200 hover:text-accent dark:hover:bg-neutral-800" onClick={() => setLang(lang === "de" ? "en" : "de")} aria-label={t("Sprache")}>
              <Languages className="h-4 w-4" />{lang.toUpperCase()}
            </button></Tip>
            <Tip text={dark ? t("Hellen Modus aktivieren") : t("Dunklen Modus aktivieren")} align="end"><button className="flex h-8 w-8 items-center justify-center rounded-full text-neutral-500 hover:bg-neutral-200 hover:text-accent dark:hover:bg-neutral-800" onClick={toggleDark} aria-label="Dark/Light">
              {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button></Tip>
            <Tip text={t("Abmelden")} align="end"><button className="flex h-8 w-8 items-center justify-center rounded-full text-neutral-500 hover:bg-red-500/15 hover:text-red-400" aria-label={t("Abmelden")}
              onClick={async () => { await api("/auth/logout", { method: "POST" }).catch(() => 0); setMe(null); }}>
              <LogOut className="h-4 w-4" />
            </button></Tip>
          </div>
        </header>
        <main className="min-w-0 flex-1 p-4 lg:p-6">
          <Page key={current.id} />
        </main>
        {jobs.length ? (
          <div className="border-t border-neutral-200 p-3 dark:border-neutral-800">
            {jobs.slice(0, 2).map((j) => (
              <Card key={j.id} className="mb-2">
                <div className="flex items-center justify-between text-sm">
                  <b>{t(j.title)}</b>
                  <span className="flex items-center gap-2">
                    {j.status === "running" || j.status === "queued" ? `${j.progress?.toFixed(0) ?? "…"} %` : j.status === "done" ? "✔" : "✖"}
                    <button onClick={() => dismissJob(j.id)} aria-label={t("Ausblenden")}><X className="h-4 w-4" /></button>
                  </span>
                </div>
                {j.progress !== null && <div className="my-1 h-1.5 rounded bg-neutral-800"><div className="h-full rounded bg-accent" style={{ width: `${j.progress}%` }} /></div>}
                <pre className="mt-1 max-h-28 overflow-auto whitespace-pre-wrap text-xs text-neutral-500">{j.log.slice(-8).join("\n")}</pre>
              </Card>
            ))}
          </div>
        ) : null}
        <footer className="border-t border-neutral-200 px-4 py-3 dark:border-neutral-800"><Credit version={me.version} /></footer>
      </div>
    </div>,
  );
}
