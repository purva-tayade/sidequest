import Link from "next/link";
import { Suspense } from "react";
import { TailorForm } from "@/components/tailor-form";
import { lastSync, listRequests } from "@/lib/data";
import { when } from "@/lib/format";

export default function TailorPage() {
  return (
    <div className="max-w-3xl">
      <h1 className="text-xl font-semibold">Tailor your resume to a job</h1>
      <p className="mt-1 text-sm text-neutral-600">
        Paste a job posting link. Your Mac runs the job researcher, profiler and resume strategist on your Claude plan,
        then the tailored resume appears here and in the Jobs list.
      </p>
      <TailorForm />
      <Suspense fallback={<p className="mt-8 text-sm text-neutral-500">Loading requests…</p>}>
        <Requests />
      </Suspense>
    </div>
  );
}

const BADGE: Record<string, string> = {
  pending: "bg-amber-50 text-amber-800", running: "bg-blue-50 text-blue-800",
  done: "bg-green-50 text-green-800", failed: "bg-red-50 text-red-800",
};

async function Requests() {
  const [reqs, synced] = await Promise.all([listRequests(), lastSync()]);
  return (
    <section className="mt-8">
      <h2 className="text-sm font-medium text-neutral-500">Requests · Mac last synced {when(synced)}</h2>
      <ul className="mt-2 divide-y divide-neutral-100 rounded-lg border border-neutral-200 bg-white">
        {reqs.length === 0 && <li className="px-4 py-3 text-sm text-neutral-500">No requests yet.</li>}
        {reqs.map((r) => (
          <li key={r.id} className="flex items-start gap-3 px-4 py-3 text-sm">
            <span className={`rounded px-2 py-0.5 text-xs ${BADGE[r.status] ?? ""}`}>{r.status}</span>
            <div className="min-w-0 flex-1">
              {r.job_id && r.title ? (
                <Link href={`/jobs/${r.job_id}`} className="font-medium hover:underline">{r.title} at {r.company}</Link>
              ) : (
                <a href={r.job_posting_url} target="_blank" rel="noreferrer" className="break-all text-neutral-700 hover:underline">{r.job_posting_url}</a>
              )}
              {r.error && <p className="mt-1 text-red-700">{r.error}</p>}
            </div>
            <span className="whitespace-nowrap text-neutral-400">{when(r.finished ?? r.created)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
