import Link from "next/link";
import { Suspense } from "react";
import { FillButton } from "@/components/fill-button";
import { StatusSelect } from "@/components/status-select";
import { Empty, MatchMeter, SponsorBadge } from "@/components/ui";
import { VIEWS, listJobs, viewCounts, type View } from "@/lib/data";

export default function JobsPage({ searchParams }: PageProps<"/">) {
  return (
    <>
      <div className="mb-6">
        <h1 className="page-title">Jobs</h1>
        <p className="mt-1 text-sm text-neutral-500">Recent postings from employers that sponsor visas, with a tailored resume for each.</p>
      </div>
      <Suspense fallback={<TableSkeleton />}>
        <Jobs searchParams={searchParams} />
      </Suspense>
    </>
  );
}

function TableSkeleton() {
  return (
    <div className="card animate-pulse space-y-3 p-4" aria-label="Loading jobs">
      {Array.from({ length: 6 }, (_, i) => <div key={i} className="h-10 rounded-md bg-neutral-100" />)}
    </div>
  );
}

async function Jobs({ searchParams }: { searchParams: PageProps<"/">["searchParams"] }) {
  const v = (await searchParams).view;
  const view: View = typeof v === "string" && v in VIEWS ? (v as View) : "todo";
  const [jobs, counts] = await Promise.all([listJobs(view), viewCounts()]);

  return (
    <>
      <div className="mb-4 inline-flex flex-wrap gap-1 rounded-xl border border-neutral-200/80 bg-white p-1 shadow-[0_1px_2px_rgb(0_0_0/0.04)]">
        {(Object.keys(VIEWS) as View[]).map((k) => {
          const on = k === view;
          return (
            <Link key={k} href={k === "todo" ? "/" : `/?view=${k}`} aria-current={on ? "page" : undefined}
              className={`flex items-center gap-2 rounded-lg px-3 py-1.5 text-sm font-medium transition ${on ? "bg-neutral-900 text-white shadow-sm" : "text-neutral-600 hover:bg-neutral-100 hover:text-neutral-900"}`}>
              {VIEWS[k].label}
              <span className={`rounded-full px-1.5 text-xs tabular-nums ${on ? "bg-white/20 text-white" : "bg-neutral-100 text-neutral-500"}`}>{counts[k]}</span>
            </Link>
          );
        })}
      </div>
      {jobs.length === 0 ? (
        <Empty>Nothing here yet.</Empty>
      ) : (
        <div className="card overflow-x-auto">
          <table className="data-table">
            <thead>
              <tr>
                <th>Posted</th><th>Role</th><th>Location</th>
                <th>Sponsorship</th><th>Match</th><th title="Open the posting, or have your Mac open it in Chrome with the form filled in (you review and submit)">Apply</th>
                <th>Resume</th><th>Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-100">
              {jobs.map((j) => (
                <tr key={j.id} className="align-top">
                  <td className="whitespace-nowrap tabular-nums text-neutral-500" title={j.date_verified ? undefined : "Date read from the listing page; check it"}>
                    {j.posted_at}{j.date_verified ? "" : <span className="text-amber-500">*</span>}
                  </td>
                  <td className="min-w-56">
                    <Link href={`/jobs/${j.id}`} className="font-medium text-neutral-900 hover:text-brand-700">{j.title}</Link>
                    <div className="mt-0.5 text-neutral-500">{j.company}{j.notes ? <span title="Has notes"> · 📝</span> : ""}</div>
                  </td>
                  <td className="text-neutral-600">{j.location}</td>
                  <td><SponsorBadge value={j.sponsorship} /></td>
                  <td><MatchMeter before={j.match_before} after={j.match_after} /></td>
                  <td>
                    <a href={j.apply_url || j.url} target="_blank" rel="noreferrer" className="link whitespace-nowrap">
                      {j.manual_reason ? "Manual" : "Open"} ↗
                    </a>
                    {j.resume_file && !j.manual_reason && j.display_status === "Not applied" && (
                      <FillButton id={j.id} status={j.fill_status} error={j.fill_error} />
                    )}
                  </td>
                  <td>
                    {j.resume_file
                      ? <a href={`/api/resumes/${j.id}`} className="badge bg-brand-50 text-brand-800 ring-brand-600/25 hover:bg-brand-100">↓ .docx</a>
                      : <span className="text-neutral-300">—</span>}
                  </td>
                  <td><StatusSelect id={j.id} value={j.display_status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
