import Link from "next/link";
import { Suspense } from "react";
import { TailorForm } from "@/components/tailor-form";
import { lastSync, listRequests } from "@/lib/data";
import { when } from "@/lib/format";

export default function TailorPage() {
  return (
    <div className="max-w-3xl">
      <h1 className="page-title">Tailor your resume to a job</h1>
      <p className="mt-1.5 text-sm leading-relaxed text-neutral-500">
        Paste a job posting link. Your Mac runs the job researcher, profiler and resume strategist on your Claude plan,
        then the tailored resume appears here and in the Jobs list.
      </p>
      <TailorForm />
      <Suspense fallback={<div className="card mt-8 h-32 animate-pulse" aria-label="Loading requests" />}>
        <Requests />
      </Suspense>
    </div>
  );
}

const BADGE: Record<string, string> = {
  pending: "bg-amber-50 text-amber-700 ring-amber-600/20", running: "bg-sky-50 text-sky-700 ring-sky-600/20",
  done: "bg-emerald-50 text-emerald-700 ring-emerald-600/20", failed: "bg-rose-50 text-rose-700 ring-rose-600/20",
};

async function Requests() {
  const [reqs, synced] = await Promise.all([listRequests(), lastSync()]);
  return (
    <section className="mt-8">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="section-label">Requests</h2>
        <span className="text-xs text-neutral-400">Mac last synced {when(synced)}</span>
      </div>
      <ul className="card mt-3 divide-y divide-neutral-100 overflow-hidden">
        {reqs.length === 0 && <li className="px-4 py-8 text-center text-sm text-neutral-500">No requests yet.</li>}
        {reqs.map((r) => (
          <li key={r.id} className="flex items-start gap-3 px-4 py-3 text-sm transition-colors hover:bg-neutral-50/80">
            <span className={`badge ${BADGE[r.status] ?? "bg-neutral-100 text-neutral-600 ring-neutral-500/20"}`}>{r.status === "running" && <span className="size-1.5 animate-pulse rounded-full bg-sky-500" />}{r.status}</span>
            <div className="min-w-0 flex-1">
              {r.job_id && r.title ? (
                <Link href={`/jobs/${r.job_id}`} className="font-medium text-neutral-900 hover:text-brand-700">{r.title} at {r.company}</Link>
              ) : (
                <a href={r.job_posting_url} target="_blank" rel="noreferrer" className="break-all text-neutral-700 hover:underline">{r.job_posting_url}</a>
              )}
              {r.error && <p className="mt-1 text-rose-700">{r.error}</p>}
            </div>
            <span className="whitespace-nowrap text-xs text-neutral-400">{when(r.finished ?? r.created)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
