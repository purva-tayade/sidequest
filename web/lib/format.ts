export function pct(v: number | null | undefined): string {
  return v == null ? "—" : `${Math.round(v)}%`;
}

export function match(before: number | null, after: number | null): string {
  if (after != null) return `${pct(before)} → ${pct(after)}`;
  return pct(before);
}

export function when(d: Date | string | null): string {
  if (!d) return "—";
  return new Date(d).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

export const SPONSOR_STYLE: Record<string, string> = {
  sponsors: "bg-emerald-50 text-emerald-700 ring-emerald-600/20",
  does_not_sponsor: "bg-rose-50 text-rose-700 ring-rose-600/20",
  unknown: "bg-neutral-100 text-neutral-600 ring-neutral-500/20",
};

export const SPONSOR_DOT: Record<string, string> = {
  sponsors: "bg-emerald-500",
  does_not_sponsor: "bg-rose-500",
  unknown: "bg-neutral-400",
};

export const STATUS_TONE: Record<string, string> = {
  "Not applied": "border-neutral-300 bg-white text-neutral-700",
  Applied: "border-sky-200 bg-sky-50 text-sky-800",
  Skipped: "border-neutral-200 bg-neutral-50 text-neutral-500",
  Interviewing: "border-violet-200 bg-violet-50 text-violet-800",
  Offer: "border-emerald-200 bg-emerald-50 text-emerald-800",
  Rejected: "border-rose-200 bg-rose-50 text-rose-700",
};
