import "server-only";
import { sql } from "./db";
import { requireUser } from "./auth";

export const STATUSES = ["Not applied", "Applied", "Skipped", "Interviewing", "Offer", "Rejected"] as const;
export type UserStatus = (typeof STATUSES)[number];
const APPLIED_LIKE = ["Applied", "Interviewing", "Offer", "Rejected"];

// The status you see: your own choice on the website if any, else what the Mac recorded.
const DISPLAY_STATUS = sql`coalesce(user_status, case status when 'applied' then 'Applied' when 'skipped' then 'Skipped' else 'Not applied' end)`;

export const VIEWS = {
  todo: { label: "To apply", where: sql`status in ('eligible','tailored') and ${DISPLAY_STATUS} = 'Not applied'` },
  applied: { label: "Applied", where: sql`${DISPLAY_STATUS} in ${sql(APPLIED_LIKE)}` },
  skipped: { label: "Skipped", where: sql`${DISPLAY_STATUS} = 'Skipped'` },
  rejected: { label: "No sponsorship", where: sql`status = 'rejected' and ${DISPLAY_STATUS} = 'Not applied'` },
} as const;
export type View = keyof typeof VIEWS;

export type JobRow = {
  id: string; title: string; company: string; location: string; posted_at: string; date_verified: boolean;
  url: string; apply_url: string; sponsorship: string | null; match_before: number | null; match_after: number | null;
  manual_reason: string | null; resume_file: string | null; display_status: UserStatus; notes: string | null;
  fill_status: string | null; fill_error: string | null;
};

export async function listJobs(view: View): Promise<JobRow[]> {
  await requireUser();
  return sql<JobRow[]>`
    select id, title, company, location, posted_at, date_verified, url, apply_url, sponsorship, match_before,
           match_after, manual_reason, resume_file, notes, ${DISPLAY_STATUS} as display_status,
           (select fr.status from fill_requests fr where fr.job_id = jobs.id order by fr.id desc limit 1) as fill_status,
           (select fr.error from fill_requests fr where fr.job_id = jobs.id order by fr.id desc limit 1) as fill_error
    from jobs where ${VIEWS[view].where}
    order by posted_at desc, match_after desc nulls last`;
}

export async function viewCounts(): Promise<Record<View, number>> {
  await requireUser();
  const out = {} as Record<View, number>;
  for (const v of Object.keys(VIEWS) as View[]) {
    const [r] = await sql<{ n: number }[]>`select count(*)::int as n from jobs where ${VIEWS[v].where}`;
    out[v] = r.n;
  }
  return out;
}

export type JobDetail = JobRow & {
  description: string | null; sponsorship_evidence: string | null; omitted_keywords: string | null;
  status: string; source: string; ats: string | null; applied_at: string | null;
};

export async function getJob(id: string): Promise<JobDetail | null> {
  await requireUser();
  const [job] = await sql<JobDetail[]>`select *, ${DISPLAY_STATUS} as display_status from jobs where id = ${id}`;
  return job ?? null;
}

export async function getResume(jobId: string) {
  await requireUser();
  const [r] = await sql<{ filename: string; content: Buffer }[]>`select filename, content from resumes where job_id = ${jobId}`;
  return r ?? null;
}

export async function setStatus(id: string, status: UserStatus) {
  await requireUser();
  if (!STATUSES.includes(status)) throw new Error("unknown status");
  await sql`update jobs set user_status = ${status}, user_updated = now() where id = ${id}`;
}

export async function setNotes(id: string, notes: string) {
  await requireUser();
  await sql`update jobs set notes = ${notes.slice(0, 5000)}, user_updated = now() where id = ${id}`;
}

export type TailorRequest = {
  id: number; job_posting_url: string; status: string; error: string | null; job_id: string | null;
  created: Date; finished: Date | null; title: string | null; company: string | null;
};

export async function listRequests(): Promise<TailorRequest[]> {
  await requireUser();
  return sql<TailorRequest[]>`
    select r.id, r.job_posting_url, r.status, r.error, r.job_id, r.created, r.finished, j.title, j.company
    from tailor_requests r left join jobs j on j.id = r.job_id order by r.id desc limit 30`;
}

export async function addRequest(url: string, writeup: string | null) {
  await requireUser();
  await sql`insert into tailor_requests (job_posting_url, personal_writeup) values (${url}, ${writeup})`;
}

export async function usage() {
  await requireUser();
  const days = await sql<{ day: Date; calls: number; searches: number; cost: number; minutes: number }[]>`
    select day, sum(calls)::int as calls, sum(web_searches)::int as searches, sum(cost_equiv_usd)::float as cost,
           round(sum(seconds)::numeric / 60)::int as minutes
    from usage_days where day > current_date - 30 group by day order by day desc`;
  const [lastSync] = await sql<{ at: Date; host: string }[]>`select at, host from sync_log order by id desc limit 1`;
  return { days, lastSync: lastSync ?? null };
}

export async function lastSync() {
  await requireUser();
  const [r] = await sql<{ at: Date }[]>`select at from sync_log order by id desc limit 1`;
  return r?.at ?? null;
}


/** Queue "auto-fill on my Mac". Returns an error message, or null when queued. */
export async function addFill(jobId: string): Promise<string | null> {
  await requireUser();
  const [job] = await sql<{ manual_reason: string | null; has_resume: boolean }[]>`
    select manual_reason, exists(select 1 from resumes r where r.job_id = j.id) as has_resume from jobs j where id = ${jobId}`;
  if (!job) return "Unknown job.";
  if (job.manual_reason) return `This one can't be auto-filled: ${job.manual_reason}`;
  if (!job.has_resume) return "Tailor a resume for this job first.";
  const [busy] = await sql`select 1 from fill_requests where job_id = ${jobId} and status in ('pending','open')`;
  if (busy) return "Already queued for your Mac.";
  await sql`insert into fill_requests (job_id) values (${jobId})`;
  return null;
}
