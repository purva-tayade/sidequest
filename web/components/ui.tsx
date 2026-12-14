import { SPONSOR_DOT, SPONSOR_STYLE, pct } from "@/lib/format";

export function Logo({ size = "md" }: { size?: "md" | "lg" }) {
  const box = size === "lg" ? "size-10 text-lg" : "size-7 text-sm";
  return (
    <span className="inline-flex items-center gap-2 font-semibold tracking-tight text-neutral-900">
      <span className={`${box} grid place-items-center rounded-lg bg-gradient-to-br from-brand-300 to-brand-500 text-neutral-900 shadow-sm`}>
        ◆
      </span>
      <span className={size === "lg" ? "text-xl" : ""}>sidequest</span>
    </span>
  );
}

export function SponsorBadge({ value }: { value: string | null }) {
  const v = value ?? "unknown";
  return (
    <span className={`badge ${SPONSOR_STYLE[v] ?? SPONSOR_STYLE.unknown}`}>
      <span className={`size-1.5 rounded-full ${SPONSOR_DOT[v] ?? SPONSOR_DOT.unknown}`} />
      {v.replaceAll("_", " ")}
    </span>
  );
}

function tone(v: number) {
  return v >= 75 ? "bg-emerald-500" : v >= 50 ? "bg-amber-400" : "bg-rose-400";
}

/** Keyword match as a small bar, with a tick where it stood before tailoring. */
export function MatchMeter({ before, after }: { before: number | null; after: number | null }) {
  const final = after ?? before;
  if (final == null) return <span className="text-neutral-400">—</span>;
  return (
    <div className="w-28" title={after != null ? `${pct(before)} before tailoring → ${pct(after)} after` : undefined}>
      <div className="flex items-baseline gap-1.5 text-sm">
        <span className="font-semibold tabular-nums text-neutral-900">{pct(final)}</span>
        {after != null && before != null && (
          <span className="text-xs tabular-nums text-neutral-400">from {pct(before)}</span>
        )}
      </div>
      <div className="relative mt-1 h-1.5 overflow-hidden rounded-full bg-neutral-100">
        <div className={`h-full rounded-full ${tone(final)}`} style={{ width: `${Math.min(final, 100)}%` }} />
        {after != null && before != null && before < after && (
          <div className="absolute inset-y-0 w-0.5 bg-white/90" style={{ left: `${Math.min(before, 100)}%` }} />
        )}
      </div>
    </div>
  );
}

export function Empty({ children }: { children: React.ReactNode }) {
  return (
    <div className="card flex flex-col items-center gap-2 px-6 py-14 text-center">
      <span className="grid size-10 place-items-center rounded-full bg-neutral-100 text-neutral-400">◇</span>
      <p className="text-sm text-neutral-500">{children}</p>
    </div>
  );
}
