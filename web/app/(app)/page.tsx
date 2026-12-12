import Link from "next/link";
import { Suspense } from "react";
import { FillButton } from "@/components/fill-button";
import { StatusSelect } from "@/components/status-select";
import { VIEWS, listJobs, viewCounts, type View } from "@/lib/data";
import { SPONSOR_STYLE, match } from "@/lib/format";

export default function JobsPage({ searchParams }: PageProps<"/">) {
  return (
    <Suspense fallback={<p className="text-sm text-neutral-500">Loading jobs…</p>}>
      <Jobs searchParams={searchParams} />
    </Suspense>
  );
}

async function Jobs({ searchParams }: { searchParams: PageProps<"/">["searchParams"] }) {
  const v = (await searchParams).view;
  const view: View = typeof v === "string" && v in VIEWS ? (v as View) : "todo";
  const [jobs, counts] = await Promise.all([listJobs(view), viewCounts()]);

  return (
    <>
      <div className="mb-4 flex gap-1 border-b border-neutral-200">
        {(Object.keys(VIEWS) as View[]).map((k) => (
          <Link key={k} href={k === "todo" ? "/" : `/?view=${k}`}
            className={`-mb-px border-b-2 px-3 py-2 text-sm ${k === view ? "border-neutral-900 font-medium" : "border-transparent text-neutral-500 hover:text-neutral-900"}`}>
            {VIEWS[k].label} <span className="text-neutral-400">{counts[k]}</span>
          </Link>
        ))}
      </div>
      {jobs.length === 0 ? (
        <p className="py-12 text-center text-sm text-neutral-500">Nothing here yet.</p>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-neutral-200 bg-white">
          <table className="w-full text-sm">
            <thead className="bg-neutral-50 text-left text-xs uppercase tracking-wide text-neutral-500">
              <tr>
                <th className="px-3 py-2">Posted</th><th className="px-3 py-2">Role</th><th className="px-3 py-2">Location</th>
                <th className="px-3 py-2">Sponsorship</th><th className="px-3 py-2">Match</th><th className="px-3 py-2" title="Open the posting, or have your Mac open it in Chrome with the form filled in (you review and submit)">Apply</th>
                <th className="px-3 py-2">Resume</th><th className="px-3 py-2">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-100">
              {jobs.map((j) => (
                <tr key={j.id} className="align-top">
                  <td className="whitespace-nowrap px-3 py-2 text-neutral-500" title={j.date_verified ? undefined : "Date read from the listing page; check it"}>
                    {j.posted_at}{j.date_verified ? "" : "*"}
                  </td>
                  <td className="px-3 py-2">
                    <Link href={`/jobs/${j.id}`} className="font-medium hover:underline">{j.title}</Link>
                    <div className="text-neutral-500">{j.company}{j.notes ? " · 📝" : ""}</div>
                  </td>
                  <td className="px-3 py-2 text-neutral-600">{j.location}</td>
                  <td className="px-3 py-2">
                    <span className={`rounded px-2 py-0.5 text-xs ${SPONSOR_STYLE[j.sponsorship ?? "unknown"] ?? SPONSOR_STYLE.unknown}`}>
                      {(j.sponsorship ?? "unknown").replaceAll("_", " ")}
                    </span>
                  </td>
                  <td className="whitespace-nowrap px-3 py-2">{match(j.match_before, j.match_after)}</td>
                  <td className="px-3 py-2">
                    <a href={j.apply_url || j.url} target="_blank" rel="noreferrer" className="whitespace-nowrap text-blue-700 hover:underline">
                      {j.manual_reason ? "Manual" : "Open"} ↗
                    </a>
                    {j.resume_file && !j.manual_reason && j.display_status === "Not applied" && (
                      <FillButton id={j.id} status={j.fill_status} error={j.fill_error} />
                    )}
                  </td>
                  <td className="px-3 py-2">
                    {j.resume_file ? <a href={`/api/resumes/${j.id}`} className="text-blue-700 hover:underline">.docx</a> : <span className="text-neutral-400">—</span>}
                  </td>
                  <td className="px-3 py-2"><StatusSelect id={j.id} value={j.display_status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
