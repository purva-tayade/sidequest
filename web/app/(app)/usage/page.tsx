import { Suspense } from "react";
import { usage } from "@/lib/data";
import { when } from "@/lib/format";

export default function UsagePage() {
  return (
    <div className="max-w-3xl">
      <h1 className="page-title">Claude usage</h1>
      <p className="mt-1.5 text-sm leading-relaxed text-neutral-500">
        Runs use your Claude Pro plan, so there is no bill. The cost column is what the same work would cost on the Claude API.
      </p>
      <Suspense fallback={<div className="card mt-6 h-48 animate-pulse" aria-label="Loading" />}>
        <Usage />
      </Suspense>
    </div>
  );
}

async function Usage() {
  const { days, lastSync } = await usage();
  const total = days.reduce((s, d) => s + d.cost, 0);
  return (
    <>
      <div className="mt-6 grid gap-4 sm:grid-cols-3">
        <Stat label="Last 30 days at API prices" value={`$${total.toFixed(2)}`} />
        <Stat label="Claude calls" value={days.reduce((s, d) => s + d.calls, 0).toLocaleString()} />
        <Stat label="Mac last synced" value={lastSync ? when(lastSync.at) : "never"} hint={lastSync?.host} />
      </div>
      <div className="card mt-4 overflow-hidden">
      <table className="data-table">
        <thead>
          <tr><th>Day</th><th className="text-right">Claude calls</th><th className="text-right">Web searches</th><th className="text-right">At API prices</th></tr>
        </thead>
        <tbody className="divide-y divide-neutral-100">
          {days.map((d) => (
            <tr key={String(d.day)}>
              <td className="tabular-nums text-neutral-700">{new Date(d.day).toISOString().slice(0, 10)}</td>
              <td className="text-right tabular-nums">{d.calls}</td><td className="text-right tabular-nums">{d.searches}</td>
              <td className="text-right font-medium tabular-nums">${d.cost.toFixed(2)}</td>
            </tr>
          ))}
          {days.length === 0 && <tr><td colSpan={4} className="py-8 text-center text-neutral-500">No usage yet.</td></tr>}
        </tbody>
      </table>
      </div>
    </>
  );
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="card p-4">
      <p className="text-xs font-medium text-neutral-500">{label}</p>
      <p className="mt-1 text-2xl font-semibold tracking-tight tabular-nums text-neutral-900">{value}</p>
      {hint && <p className="mt-0.5 truncate text-xs text-neutral-400">{hint}</p>}
    </div>
  );
}
