import Link from "next/link";
import { notFound } from "next/navigation";
import { DemoStatus, Disabled } from "@/components/demo";
import { MatchMeter, SponsorBadge } from "@/components/ui";
import { DEMO_JOBS } from "@/lib/demo-data";

export function generateStaticParams() {
  return DEMO_JOBS.map((j) => ({ id: j.id }));
}

export default async function DemoJobPage({ params }: PageProps<"/demo/jobs/[id]">) {
  const { id } = await params;
  const job = DEMO_JOBS.find((j) => j.id === id);
  if (!job) notFound();
  return (
    <article className="max-w-4xl">
      <Link href="/demo" className="text-sm font-medium text-neutral-500 transition hover:text-neutral-900">← All jobs</Link>

      <header className="card mt-3 p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <h1 className="page-title">{job.title}</h1>
            <p className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-neutral-600">
              <span className="font-medium text-neutral-800">{job.company}</span>
              <span className="text-neutral-300">•</span>{job.location}
              <span className="text-neutral-300">•</span>posted {job.posted_at}{job.date_verified ? "" : <span className="text-amber-500" title="Date read from the listing page; check it">*</span>}
            </p>
          </div>
          <DemoStatus value={job.display_status} />
        </div>

        <div className="mt-5 flex flex-wrap gap-2">
          <Disabled className="btn-primary">{job.manual_reason ? "Open posting" : "Open application"} ↗</Disabled>
          {job.has_resume && <Disabled className="btn-secondary">↓ Download tailored resume</Disabled>}
        </div>
        {job.manual_reason && (
          <p className="mt-3 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800 ring-1 ring-amber-600/15 ring-inset">
            Apply manually: {job.manual_reason}
          </p>
        )}
      </header>

      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <section className="card p-5">
          <h2 className="section-label">Sponsorship</h2>
          <div className="mt-3"><SponsorBadge value={job.sponsorship} /></div>
          <p className="mt-3 whitespace-pre-wrap text-sm leading-relaxed text-neutral-700">{job.sponsorship_evidence}</p>
        </section>
        <section className="card p-5">
          <h2 className="section-label">Keyword match</h2>
          <div className="mt-3"><MatchMeter before={job.match_before} after={job.match_after} /></div>
          <h3 className="mt-5 text-sm font-medium text-neutral-500">Left out (no evidence you have them)</h3>
          <p className="mt-1 text-sm leading-relaxed text-neutral-700">{job.omitted_keywords || "—"}</p>
        </section>
      </div>

      <section className="card mt-4 p-5">
        <h2 className="section-label">Notes</h2>
        <textarea readOnly disabled defaultValue={job.notes} rows={3} placeholder="Recruiter, referral, follow-up date…"
          className="input mt-3 cursor-not-allowed bg-neutral-50" />
      </section>

      <details className="card group mt-4 p-5">
        <summary className="flex cursor-pointer list-none items-center justify-between text-sm font-semibold text-neutral-800">
          Job description
          <span className="text-neutral-400 transition group-open:rotate-180">▾</span>
        </summary>
        <pre className="mt-4 whitespace-pre-wrap border-t border-neutral-100 pt-4 font-sans text-sm leading-relaxed text-neutral-700">{job.description}</pre>
      </details>
    </article>
  );
}
