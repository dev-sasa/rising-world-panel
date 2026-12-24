import { createContext, ReactNode, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, ApiError, Job, Role, setCsrf } from "./api";
import { getLang, Lang, translate } from "./i18n";

export interface Me {
  username: string;
  role: Role;
  csrf: string;
  totp_enabled: boolean;
  discord_name?: string | null;
  avatar?: string | null;
  discord_available?: boolean;
  version?: string;
}

interface Toast {
  id: number;
  kind: "ok" | "err" | "info";
  text: string;
}

interface AppCtx {
  me: Me | null;
  setMe: (m: Me | null) => void;
  lang: Lang;
  setLang: (l: Lang) => void;
  t: (s: string, vars?: Record<string, string | number>) => string;
  dark: boolean;
  toggleDark: () => void;
  toast: (kind: Toast["kind"], text: string) => void;
  toasts: Toast[];
  track: (job: Job, onDone?: (j: Job) => void) => void;
  jobs: Job[];
  dismissJob: (id: string) => void;
  fail: (e: unknown) => void;
}

const Ctx = createContext<AppCtx>(null as unknown as AppCtx);
export const useApp = () => useContext(Ctx);

export function AppProvider({ children }: { children: ReactNode }) {
  const [me, setMeState] = useState<Me | null>(null);
  const [lang, setLangState] = useState<Lang>(getLang());
  const [dark, setDark] = useState(localStorage.getItem("rwp-theme") !== "light");
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const seq = useRef(0);
  const callbacks = useRef<Record<string, (j: Job) => void>>({});

  const setMe = useCallback((m: Me | null) => {
    setMeState(m);
    setCsrf(m?.csrf ?? "");
  }, []);
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("rwp-theme", dark ? "dark" : "light");
  }, [dark]);
  useEffect(() => {
    document.documentElement.lang = lang;
    localStorage.setItem("rwp-lang", lang);
  }, [lang]);
  useEffect(() => {
    const h = () => setMe(null);
    window.addEventListener("rwp-unauthorized", h);
    return () => window.removeEventListener("rwp-unauthorized", h);
  }, [setMe]);

  const toast = useCallback((kind: Toast["kind"], text: string) => {
    const id = ++seq.current;
    setToasts((t) => [...t, { id, kind, text }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), kind === "err" ? 8000 : 4000);
  }, []);
  const fail = useCallback((e: unknown) => toast("err", e instanceof Error ? e.message : String(e)), [toast]);

  const track = useCallback(
    (job: Job, onDone?: (j: Job) => void) => {
      setJobs((j) => [job, ...j.filter((x) => x.id !== job.id)]);
      if (onDone) callbacks.current[job.id] = onDone;
      const poll = async () => {
        try {
          const j = await api<Job>(`/jobs/${job.id}`);
          setJobs((all) => all.map((x) => (x.id === j.id ? j : x)));
          if (j.status === "done" || j.status === "failed") {
            const l = getLang();
            toast(j.status === "done" ? "ok" : "err", j.status === "done" ? `${translate(l, j.title)}: ${translate(l, "fertig")}` : `${translate(l, j.title)}: ${translate(l, j.error ?? "fehlgeschlagen")}`);
            callbacks.current[j.id]?.(j);
            delete callbacks.current[j.id];
            return;
          }
        } catch (e) {
          if (e instanceof ApiError && e.status === 404) return;
        }
        setTimeout(poll, 1000);
      };
      setTimeout(poll, 400);
    },
    [toast],
  );

  const value: AppCtx = {
    me, setMe, lang, setLang: setLangState, t: (s, vars) => translate(lang, s, vars), dark, toggleDark: () => setDark((d) => !d),
    toast, toasts, track, jobs, dismissJob: (id) => setJobs((j) => j.filter((x) => x.id !== id)), fail,
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

/** Periodisches Laden mit Fehlerbehandlung. */
export function usePoll<T>(path: string | null, intervalMs = 0, params?: Record<string, string | number>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const key = JSON.stringify(params ?? {});
  const load = useCallback(async () => {
    if (!path) return;
    try {
      setData(await api<T>(path, { params }));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, key]);
  useEffect(() => {
    load();
    if (!intervalMs) return;
    const id = setInterval(load, intervalMs);
    return () => clearInterval(id);
  }, [load, intervalMs]);
  return { data, error, reload: load, setData };
}
