import { Suspense } from "react";
import { usage } from "@/lib/data";
import { when } from "@/lib/format";

export default function UsagePage() {
  return (
    <div className="max-w-3xl">
      <h1 className="text-xl font-semibold">Claude usage</h1>
      <p className="mt-1 text-sm text-neutral-600">
        Runs use your Claude Pro plan, so there is no bill. The cost column is what the same work would cost on the Claude API.
      </p>
      <Suspense fallback={<p className="mt-6 text-sm text-neutral-500">Loading…</p>}>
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
      <p className="mt-4 text-sm text-neutral-600">
        Mac last synced: {lastSync ? `${when(lastSync.at)} (${lastSync.host})` : "never"} · last 30 days: ${total.toFixed(2)} at API prices
      </p>
      <table className="mt-4 w-full rounded-lg border border-neutral-200 bg-white text-sm">
        <thead className="bg-neutral-50 text-left text-xs uppercase tracking-wide text-neutral-500">
          <tr><th className="px-3 py-2">Day</th><th className="px-3 py-2">Claude calls</th><th className="px-3 py-2">Web searches</th><th className="px-3 py-2">At API prices</th></tr>
        </thead>
        <tbody className="divide-y divide-neutral-100">
          {days.map((d) => (
            <tr key={String(d.day)}>
              <td className="px-3 py-2">{new Date(d.day).toISOString().slice(0, 10)}</td>
              <td className="px-3 py-2">{d.calls}</td><td className="px-3 py-2">{d.searches}</td>
              <td className="px-3 py-2">${d.cost.toFixed(2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
