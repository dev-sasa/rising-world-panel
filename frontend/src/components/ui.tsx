import { ButtonHTMLAttributes, ReactNode, useEffect, useState } from "react";
import { Loader2, X } from "lucide-react";
import { useApp } from "../lib/app";

export function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(" ");
}

type Variant = "primary" | "ghost" | "danger" | "subtle";
export function Button({ variant = "subtle", busy, className, children, disabled, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean }) {
  const styles: Record<Variant, string> = {
    primary: "bg-accent text-black hover:bg-green-400 font-medium",
    danger: "bg-red-600 text-white hover:bg-red-500",
    subtle: "bg-neutral-200 hover:bg-neutral-300 dark:bg-neutral-800 dark:hover:bg-neutral-700",
    ghost: "hover:bg-neutral-200 dark:hover:bg-neutral-800",
  };
  return (
    <button
      type="button"
      disabled={disabled || busy}
      className={cx("inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm transition disabled:cursor-not-allowed disabled:opacity-50", styles[variant], className)}
      {...rest}
    >
      {busy && <Loader2 className="h-4 w-4 animate-spin" />}
      {children}
    </button>
  );
}

export function Card({ title, actions, children, className }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  const { t } = useApp();
  return (
    <section className={cx("rounded-xl border border-neutral-200 bg-white p-4 shadow-sm dark:border-neutral-800 dark:bg-neutral-900", className)}>
      {(title || actions) && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-neutral-500 dark:text-neutral-400">{typeof title === "string" ? t(title) : title}</h2>
          <div className="flex flex-wrap gap-2">{actions}</div>
        </div>
      )}
      {children}
    </section>
  );
}

export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  const { t } = useApp();
  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
      <h1 className="text-2xl font-bold">{t(title)}</h1>
      <div className="flex flex-wrap gap-2">{children}</div>
    </div>
  );
}

const BADGES = {
  green: "bg-green-500/15 text-green-600 dark:text-green-400",
  red: "bg-red-500/15 text-red-600 dark:text-red-400",
  yellow: "bg-yellow-500/15 text-yellow-700 dark:text-yellow-400",
  gray: "bg-neutral-500/15 text-neutral-600 dark:text-neutral-400",
  blue: "bg-blue-500/15 text-blue-600 dark:text-blue-400",
};
export function Badge({ color = "gray", children }: { color?: keyof typeof BADGES; children: ReactNode }) {
  return <span className={cx("inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium", BADGES[color])}>{children}</span>;
}

export function Notice({ kind = "info", children }: { kind?: "info" | "warn" | "error"; children: ReactNode }) {
  const c = { info: "border-blue-500/40 bg-blue-500/10", warn: "border-yellow-500/50 bg-yellow-500/10", error: "border-red-500/50 bg-red-500/10" }[kind];
  return <div className={cx("rounded-md border px-3 py-2 text-sm", c)}>{children}</div>;
}

export function Spinner() {
  return <Loader2 className="mx-auto h-6 w-6 animate-spin text-neutral-400" />;
}

export const inputCls =
  "w-full rounded-md border border-neutral-300 bg-white px-2.5 py-1.5 text-sm outline-none focus:border-accent dark:border-neutral-700 dark:bg-neutral-950";

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  const { t } = useApp();
  return (
    <label className="block text-sm">
      <span className="mb-1 block font-medium">{t(label)}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-neutral-500">{t(hint)}</span>}
    </label>
  );
}

export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const { t } = useApp();
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={cx("max-h-[90vh] w-full overflow-auto rounded-xl border border-neutral-700 bg-white p-5 shadow-xl dark:bg-neutral-900", wide ? "max-w-4xl" : "max-w-lg")}>
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-lg font-semibold">{t(title)}</h3>
          <button aria-label={t("Schließen")} onClick={onClose}>
            <X className="h-5 w-5" />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

// ---- Bestätigungsdialog (promise-basiert) -------------------------------------------
interface ConfirmReq {
  message: ReactNode;
  confirmLabel: string;
  danger: boolean;
  typeToConfirm?: string;
  resolve: (ok: boolean) => void;
}
let pushConfirm: ((r: ConfirmReq) => void) | null = null;

export function confirmAction(message: ReactNode, opts: { label?: string; danger?: boolean; typeToConfirm?: string } = {}): Promise<boolean> {
  return new Promise((resolve) => {
    pushConfirm?.({ message, confirmLabel: opts.label ?? "Bestätigen", danger: opts.danger ?? true, typeToConfirm: opts.typeToConfirm, resolve });
  });
}

export function ConfirmHost() {
  const { t } = useApp();
  const [req, setReq] = useState<ConfirmReq | null>(null);
  const [typed, setTyped] = useState("");
  useEffect(() => {
    pushConfirm = (r) => {
      setTyped("");
      setReq(r);
    };
    return () => {
      pushConfirm = null;
    };
  }, []);
  if (!req) return null;
  const done = (ok: boolean) => {
    req.resolve(ok);
    setReq(null);
  };
  return (
    <Modal title={t("Bestätigen")} onClose={() => done(false)}>
      <div className="mb-4 text-sm">{typeof req.message === "string" ? t(req.message) : req.message}</div>
      {req.typeToConfirm && (
        <Field label={t("Zur Bestätigung „{x}“ eingeben").replace("{x}", req.typeToConfirm)}>
          <input className={inputCls} value={typed} onChange={(e) => setTyped(e.target.value)} autoFocus />
        </Field>
      )}
      <div className="mt-4 flex justify-end gap-2">
        <Button onClick={() => done(false)}>{t("Abbrechen")}</Button>
        <Button variant={req.danger ? "danger" : "primary"} disabled={!!req.typeToConfirm && typed !== req.typeToConfirm} onClick={() => done(true)}>
          {t(req.confirmLabel)}
        </Button>
      </div>
    </Modal>
  );
}

// ---- Diagramme (reines SVG, keine Abhängigkeit) --------------------------------------
export function LineChart({ series, height = 140, max = 100, unit = "%" }: { series: { name: string; color: string; points: (number | null)[] }[]; height?: number; max?: number; unit?: string }) {
  const { t } = useApp();
  const w = 600;
  const n = Math.max(2, ...series.map((s) => s.points.length));
  const x = (i: number) => (i / (n - 1)) * w;
  const y = (v: number) => height - (Math.min(v, max) / max) * (height - 4) - 2;
  return (
    <div>
      <svg viewBox={`0 0 ${w} ${height}`} className="w-full" preserveAspectRatio="none" role="img" aria-label={t("Verlaufsdiagramm")}>
        {[0, 0.5, 1].map((f) => (
          <line key={f} x1="0" x2={w} y1={height - f * (height - 4) - 2} y2={height - f * (height - 4) - 2} stroke="currentColor" strokeOpacity="0.12" />
        ))}
        {series.map((s) => {
          let d = "";
          let pen = false;
          s.points.forEach((v, i) => {
            if (v === null || v === undefined) {
              pen = false;
              return;
            }
            d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)} `;
            pen = true;
          });
          return <path key={s.name} d={d} fill="none" stroke={s.color} strokeWidth="2" vectorEffect="non-scaling-stroke" />;
        })}
      </svg>
      <div className="mt-1 flex flex-wrap gap-3 text-xs text-neutral-500">
        {series.map((s) => (
          <span key={s.name} className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full" style={{ background: s.color }} />
            {s.name}
          </span>
        ))}
        <span className="ml-auto">0–{max} {unit}</span>
      </div>
    </div>
  );
}

export function Meter({ label, value, detail }: { label: string; value: number | null | undefined; detail?: string }) {
  const v = value ?? 0;
  const color = v > 90 ? "bg-red-500" : v > 75 ? "bg-yellow-500" : "bg-accent";
  return (
    <div>
      <div className="mb-1 flex justify-between gap-3 text-sm">
        <span className="min-w-0 truncate" title={label}>{label}</span>
        <span className="shrink-0 whitespace-nowrap text-neutral-500">{value === null || value === undefined ? "–" : `${v.toFixed(1)} %`} {detail}</span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-neutral-200 dark:bg-neutral-800">
        <div className={cx("h-full transition-all", color)} style={{ width: `${Math.min(100, v)}%` }} />
      </div>
    </div>
  );
}

export function Empty({ children }: { children?: ReactNode }) {
  const { t } = useApp();
  return <p className="py-6 text-center text-sm text-neutral-500">{children ?? t("Keine Einträge")}</p>;
}

export function Table({ head, children }: { head: string[]; children: ReactNode }) {
  const { t } = useApp();
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-neutral-200 text-xs uppercase text-neutral-500 dark:border-neutral-800">
          <tr>{head.map((h) => <th key={h} className="px-2 py-2 font-medium">{t(h)}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-neutral-200 dark:divide-neutral-800">{children}</tbody>
      </table>
    </div>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { id: T; label: string }[]; value: T; onChange: (v: T) => void }) {
  const { t } = useApp();
  return (
    <div className="mb-3 flex flex-wrap gap-1 border-b border-neutral-200 dark:border-neutral-800">
      {tabs.map((tab) => (
        <button key={tab.id} onClick={() => onChange(tab.id)}
          className={cx("-mb-px border-b-2 px-3 py-2 text-sm", value === tab.id ? "border-accent text-accent" : "border-transparent text-neutral-500 hover:text-neutral-300")}>
          {t(tab.label)}
        </button>
      ))}
    </div>
  );
}
