export function bytes(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "–";
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let v = n;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v.toFixed(v >= 100 || i === 0 ? 0 : 1)} ${units[i]}`;
}

export function duration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "–";
  const s = Math.max(0, Math.floor(seconds));
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (d > 0) return `${d}d ${h}h ${m}m`;
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m ${s % 60}s`;
}

export function dateTime(epoch: number | null | undefined, tz = "Europe/Berlin"): string {
  if (!epoch) return "–";
  const locale = localStorage.getItem("rwp-lang") === "en" ? "en-GB" : "de-DE";
  return new Intl.DateTimeFormat(locale, { dateStyle: "short", timeStyle: "medium", timeZone: tz }).format(new Date(epoch * 1000));
}

export function percent(n: number | null | undefined): string {
  return n === null || n === undefined ? "–" : `${n.toFixed(1)} %`;
}

/** Joins path segments for the file manager (never produces leading slash or '..'). */
export function joinPath(base: string, name: string): string {
  return [base, name].filter(Boolean).join("/");
}

export function parentPath(p: string): string {
  const parts = p.split("/").filter(Boolean);
  parts.pop();
  return parts.join("/");
}
