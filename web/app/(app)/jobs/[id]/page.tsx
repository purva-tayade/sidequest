import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { StatusSelect } from "@/components/status-select";
import { NotesForm } from "@/components/notes-form";
import { getJob } from "@/lib/data";
import { SPONSOR_STYLE, match } from "@/lib/format";

export default function JobPage({ params }: PageProps<"/jobs/[id]">) {
  return (
    <Suspense fallback={<p className="text-sm text-neutral-500">Loading…</p>}>
      <Job params={params} />
    </Suspense>
  );
}

async function Job({ params }: { params: PageProps<"/jobs/[id]">["params"] }) {
  const job = await getJob((await params).id);
  if (!job) notFound();
  return (
    <article className="max-w-4xl">
      <Link href="/" className="text-sm text-neutral-500 hover:text-neutral-900">← Jobs</Link>
      <div className="mt-2 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">{job.title}</h1>
          <p className="text-neutral-600">{job.company} · {job.location} · posted {job.posted_at}{job.date_verified ? "" : "*"}</p>
        </div>
        <StatusSelect id={job.id} value={job.display_status} />
      </div>

      <div className="mt-4 flex flex-wrap gap-3 text-sm">
        <a href={job.apply_url || job.url} target="_blank" rel="noreferrer"
          className="rounded-md bg-neutral-900 px-3 py-2 text-white">{job.manual_reason ? "Open posting" : "Open application"} ↗</a>
        {job.resume_file && <a href={`/api/resumes/${job.id}`} className="rounded-md border border-neutral-300 bg-white px-3 py-2">Download tailored resume</a>}
      </div>
      {job.manual_reason && <p className="mt-2 text-sm text-neutral-500">Apply manually: {job.manual_reason}</p>}

      <dl className="mt-6 grid gap-4 rounded-lg border border-neutral-200 bg-white p-4 text-sm sm:grid-cols-2">
        <div>
          <dt className="text-neutral-500">Sponsorship</dt>
          <dd className="mt-1">
            <span className={`rounded px-2 py-0.5 text-xs ${SPONSOR_STYLE[job.sponsorship ?? "unknown"] ?? SPONSOR_STYLE.unknown}`}>
              {(job.sponsorship ?? "unknown").replaceAll("_", " ")}
            </span>
            <p className="mt-2 whitespace-pre-wrap text-neutral-700">{job.sponsorship_evidence || "Not checked"}</p>
          </dd>
        </div>
        <div>
          <dt className="text-neutral-500">Keyword match</dt>
          <dd className="mt-1">{match(job.match_before, job.match_after)}</dd>
          <dt className="mt-3 text-neutral-500">Left out (no evidence you have them)</dt>
          <dd className="mt-1 text-neutral-700">{job.omitted_keywords || "—"}</dd>
        </div>
      </dl>

      <section className="mt-6">
        <h2 className="text-sm font-medium text-neutral-500">Notes</h2>
        <NotesForm id={job.id} notes={job.notes ?? ""} />
      </section>

      {job.description && (
        <details className="mt-6 rounded-lg border border-neutral-200 bg-white p-4">
          <summary className="cursor-pointer text-sm font-medium">Job description</summary>
          <pre className="mt-3 whitespace-pre-wrap font-sans text-sm text-neutral-700">{job.description}</pre>
        </details>
      )}
    </article>
  );
}

