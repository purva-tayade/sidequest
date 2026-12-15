import Link from "next/link";
import { Suspense } from "react";
import { DemoStatus, Disabled } from "@/components/demo";
import { Empty, MatchMeter, SponsorBadge } from "@/components/ui";
import { DEMO_JOBS, DEMO_VIEWS, type DemoView } from "@/lib/demo-data";

const FILL_TEXT: Record<string, { text: string; tone: string }> = {
  pending: { text: "Waiting for Mac", tone: "text-amber-600" },
  applied: { text: "Submitted", tone: "text-emerald-700" },
};

export default function DemoJobsPage({ searchParams }: PageProps<"/demo">) {
  return (
    <>
      <div className="mb-6">
        <h1 className="page-title">Jobs</h1>
        <p className="mt-1 text-sm text-neutral-500">Recent postings from employers that sponsor visas, with a tailored resume for each.</p>
      </div>
      <Suspense fallback={<div className="card h-64 animate-pulse" aria-label="Loading jobs" />}>
        <Jobs searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Jobs({ searchParams }: { searchParams: PageProps<"/demo">["searchParams"] }) {
  const v = (await searchParams).view;
  const view: DemoView = typeof v === "string" && v in DEMO_VIEWS ? (v as DemoView) : "todo";
  const jobs = DEMO_JOBS.filter(DEMO_VIEWS[view].match)
    .sort((a, b) => b.posted_at.localeCompare(a.posted_at) || (b.match_after ?? 0) - (a.match_after ?? 0));

  return (
    <>
      <div className="mb-4 inline-flex flex-wrap gap-1 rounded-xl border border-neutral-200/80 bg-white p-1 shadow-[0_1px_2px_rgb(0_0_0/0.04)]">
        {(Object.keys(DEMO_VIEWS) as DemoView[]).map((k) => {
          const on = k === view;
          return (
            <Link key={k} href={k === "todo" ? "/demo" : `/demo?view=${k}`} aria-current={on ? "page" : undefined}
              className={`flex items-center gap-2 rounded-lg px-3 py-1.5 text-sm font-medium transition ${on ? "bg-neutral-900 text-white shadow-sm" : "text-neutral-600 hover:bg-neutral-100 hover:text-neutral-900"}`}>
              {DEMO_VIEWS[k].label}
              <span className={`rounded-full px-1.5 text-xs tabular-nums ${on ? "bg-white/20 text-white" : "bg-neutral-100 text-neutral-500"}`}>
                {DEMO_JOBS.filter(DEMO_VIEWS[k].match).length}
              </span>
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
                <th>Posted</th><th>Role</th><th>Location</th><th>Sponsorship</th><th>Match</th><th>Apply</th><th>Resume</th><th>Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-100">
              {jobs.map((j) => {
                const fill = j.fill_status ? FILL_TEXT[j.fill_status] : undefined;
                return (
                  <tr key={j.id} className="align-top">
                    <td className="whitespace-nowrap tabular-nums text-neutral-500" title={j.date_verified ? undefined : "Date read from the listing page; check it"}>
                      {j.posted_at}{j.date_verified ? "" : <span className="text-amber-500">*</span>}
                    </td>
                    <td className="min-w-56">
                      <Link href={`/demo/jobs/${j.id}`} className="font-medium text-neutral-900 hover:text-brand-700">{j.title}</Link>
                      <div className="mt-0.5 text-neutral-500">{j.company}{j.notes ? <span title="Has notes"> · 📝</span> : ""}</div>
                    </td>
                    <td className="text-neutral-600">{j.location}</td>
                    <td><SponsorBadge value={j.sponsorship} /></td>
                    <td><MatchMeter before={j.match_before} after={j.match_after} /></td>
                    <td>
                      <span className="link cursor-not-allowed whitespace-nowrap" title="Sample job: there's no real posting">
                        {j.manual_reason ? "Manual" : "Open"} ↗
                      </span>
                      {j.has_resume && !j.manual_reason && j.display_status === "Not applied" && !fill && (
                        <div className="mt-1">
                          <Disabled className="whitespace-nowrap rounded-md border border-neutral-300 bg-white px-2 py-1 text-xs font-medium text-neutral-700 shadow-sm">
                            Auto-fill on my Mac
                          </Disabled>
                        </div>
                      )}
                      {fill && <div className={`mt-1 whitespace-nowrap text-xs ${fill.tone}`}>{fill.text}</div>}
                    </td>
                    <td>
                      {j.has_resume
                        ? <Disabled className="badge bg-brand-50 text-brand-800 ring-brand-600/25">↓ .docx</Disabled>
                        : <span className="text-neutral-300">—</span>}
                    </td>
                    <td><DemoStatus value={j.display_status} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
