import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Download, Pause, Play, Send } from "lucide-react";
import { api, apiUrl, hasRole } from "../lib/api";
import { useApp, usePoll } from "../lib/app";
import { bytes, dateTime } from "../lib/format";
import { Button, Card, cx, inputCls, Notice, PageHeader, Table, Tabs } from "../components/ui";

interface Line { ts: number | null; text: string; level: "info" | "warn" | "error" }
const MAX = 5000;

function useConsole() {
  const [lines, setLines] = useState<Line[]>([]);
  const [connected, setConnected] = useState(false);
  useEffect(() => {
    let ws: WebSocket | null = null;
    let timer: number | undefined;
    let stopped = false;
    let attempt = 0;
    const connect = () => {
      const proto = window.location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${window.location.host}/api/ws/console`);
      ws.onopen = () => { setConnected(true); attempt = 0; };
      ws.onmessage = (ev) => {
        const m = JSON.parse(ev.data);
        if (m.type === "snapshot") setLines(m.lines);
        else if (m.type === "line") setLines((l) => [...l.slice(-(MAX - 1)), { ts: m.ts, text: m.text, level: m.level }]);
      };
      ws.onclose = () => {
        setConnected(false);
        if (!stopped) { attempt++; timer = window.setTimeout(connect, Math.min(15000, 1000 * attempt)); }
      };
    };
    connect();
    return () => { stopped = true; clearTimeout(timer); ws?.close(); };
  }, []);
  return { lines, connected };
}

function LogFiles() {
  const { data } = usePoll<{ name: string; size: number; modified: number }[]>("/console/logs");
  const [sel, setSel] = useState<string | null>(null);
  const [text, setText] = useState("");
  const { t, fail } = useApp();
  async function open(name: string) {
    setSel(name);
    try { setText(await api<string>(`/console/logs/${encodeURIComponent(name)}`)); } catch (e) { fail(e); }
  }
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Card title="Logdateien" className="lg:col-span-1">
        <Table head={["Name", "Größe", ""]}>
          {(data ?? []).map((f) => (
            <tr key={f.name} className={cx(sel === f.name && "bg-accent/10")}>
              <td className="px-2 py-1.5"><button className="text-left underline-offset-2 hover:underline" onClick={() => open(f.name)}>{f.name}</button><div className="text-xs text-neutral-500">{dateTime(f.modified)}</div></td>
              <td className="px-2">{bytes(f.size)}</td>
              <td><a href={apiUrl(`/console/logs/${encodeURIComponent(f.name)}/download`)}><Download className="h-4 w-4" /></a></td>
            </tr>
          ))}
        </Table>
      </Card>
      <Card title={sel ?? "Inhalt (letzte 256 KB)"} className="lg:col-span-2">
        <pre className="max-h-[60vh] overflow-auto whitespace-pre-wrap font-mono text-xs">{text || t("Datei auswählen.")}</pre>
      </Card>
    </div>
  );
}

export default function Console() {
  const { t, me, fail } = useApp();
  const { lines, connected } = useConsole();
  const [tab, setTab] = useState<"live" | "files">("live");
  const [filter, setFilter] = useState("");
  const [level, setLevel] = useState<"all" | "warn" | "error">("all");
  const [auto, setAuto] = useState(true);
  const [cmd, setCmd] = useState("");
  const history = useRef<string[]>([]);
  const hpos = useRef(-1);
  const box = useRef<HTMLDivElement>(null);
  const canSend = hasRole(me?.role, "moderator");

  const shown = useMemo(() => {
    const f = filter.toLowerCase();
    return lines.filter((l) => (level === "all" || (level === "error" ? l.level === "error" : l.level !== "info")) && (!f || l.text.toLowerCase().includes(f)));
  }, [lines, filter, level]);

  useEffect(() => { if (auto && box.current) box.current.scrollTop = box.current.scrollHeight; }, [shown, auto]);
  const onScroll = useCallback(() => {
    const el = box.current;
    if (el && el.scrollHeight - el.scrollTop - el.clientHeight > 40 && auto) setAuto(false);
  }, [auto]);

  async function send() {
    const c = cmd.trim();
    if (!c) return;
    try {
      await api("/console/command", { body: { command: c } });
      history.current = [c, ...history.current.filter((x) => x !== c)].slice(0, 100);
      hpos.current = -1;
      setCmd("");
    } catch (e) { fail(e); }
  }
  const color = { info: "", warn: "text-yellow-500", error: "text-red-500" };
  return (
    <div className="space-y-3">
      <PageHeader title={t("Konsole")}>
        <span className={cx("self-center text-sm", connected ? "text-green-500" : "text-yellow-500")}>● {connected ? t("Verbunden") : t("Verbinde neu…")}</span>
      </PageHeader>
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "live", label: "Live" }, { id: "files", label: t("Logdateien") }]} />
      {tab === "files" ? (hasRole(me?.role, "moderator") ? <LogFiles /> : <Notice>{t("Nur für Moderatoren.")}</Notice>) : (
        <Card>
          <div className="mb-2 flex flex-wrap gap-2">
            <input className={cx(inputCls, "max-w-xs")} placeholder={t("Suche") + "…"} value={filter} onChange={(e) => setFilter(e.target.value)} />
            <select className={cx(inputCls, "w-auto")} value={level} onChange={(e) => setLevel(e.target.value as typeof level)}>
              <option value="all">{t("Alle")}</option><option value="warn">{t("Warnungen")}+{t("Fehler")}</option><option value="error">{t("Fehler")}</option>
            </select>
            <Button onClick={() => setAuto(!auto)}>{auto ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}{auto ? t("Pausieren") : t("Fortsetzen")}</Button>
            {canSend && <a href={apiUrl("/console/download")}><Button><Download className="h-4 w-4" />{t("Konsole herunterladen")}</Button></a>}
          </div>
          <div ref={box} onScroll={onScroll} className="h-[55vh] overflow-auto rounded-md bg-black p-2 font-mono text-xs leading-5 text-neutral-200">
            {shown.length === 0 && <p className="text-neutral-500">{t("Noch keine Ausgabe. Echte Serverausgaben erscheinen, sobald der Server in der tmux-Sitzung läuft.")}</p>}
            {shown.map((l, i) => (
              <div key={i} className={cx("whitespace-pre-wrap break-all", color[l.level])}>
                <span className="mr-2 select-none text-neutral-600">{l.ts ? new Date(l.ts * 1000).toLocaleTimeString("de-DE", { timeZone: "Europe/Berlin" }) : "        "}</span>{l.text}
              </div>
            ))}
          </div>
          {canSend ? (
            <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); send(); }}>
              <input className={cx(inputCls, "font-mono")} value={cmd} maxLength={500} placeholder={t("Befehl an den Rising-World-Server …")} onChange={(e) => setCmd(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "ArrowUp") { e.preventDefault(); hpos.current = Math.min(hpos.current + 1, history.current.length - 1); setCmd(history.current[hpos.current] ?? ""); }
                  if (e.key === "ArrowDown") { e.preventDefault(); hpos.current = Math.max(hpos.current - 1, -1); setCmd(history.current[hpos.current] ?? ""); }
                }} />
              <Button variant="primary" type="submit"><Send className="h-4 w-4" />{t("Senden")}</Button>
            </form>
          ) : <Notice>{t("Beobachter dürfen keine Befehle senden.")}</Notice>}
          <p className="mt-2 text-xs text-neutral-500">{t("Befehle gehen ausschließlich an die Konsole des Rising-World-Servers (tmux), es gibt keine Linux-Shell.")}</p>
        </Card>
      )}
    </div>
  );
}
