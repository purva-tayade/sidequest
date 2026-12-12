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
  sponsors: "bg-green-50 text-green-800",
  does_not_sponsor: "bg-red-50 text-red-800",
  unknown: "bg-neutral-100 text-neutral-600",
};
