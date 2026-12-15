// Sample data for the public demo at /demo. Every company, job and link here is made up.

export type DemoStatus = "Not applied" | "Applied" | "Skipped" | "Interviewing" | "Offer" | "Rejected";

export type DemoJob = {
  id: string; title: string; company: string; location: string; posted_at: string; date_verified: boolean;
  sponsorship: "sponsors" | "does_not_sponsor" | "unknown"; sponsorship_evidence: string;
  match_before: number | null; match_after: number | null; omitted_keywords: string;
  manual_reason: string | null; has_resume: boolean; status: "tailored" | "rejected"; display_status: DemoStatus;
  fill_status: string | null; notes: string; description: string;
};

const PM_DESC = (company: string, focus: string) => `About ${company}
${company} builds ${focus}. We're hiring a product manager to own the roadmap for our data platform.

What you'll do
- Own discovery, prioritization and delivery for two engineering squads
- Define success metrics and run experiments with analytics partners
- Write clear specs and work closely with design, data science and engineering
- Turn customer feedback and usage data into a roadmap

What you bring
- 5+ years of product management, ideally on data or AI products
- Comfort with SQL and dashboards (Tableau, Power BI or Looker)
- Experience with agile delivery, A/B testing and stakeholder management
- Visa sponsorship is available for this role.`;

const job = (j: Partial<DemoJob> & Pick<DemoJob, "id" | "title" | "company" | "location" | "posted_at">): DemoJob => ({
  date_verified: true, sponsorship: "sponsors", match_before: null, match_after: null, omitted_keywords: "",
  manual_reason: null, has_resume: true, status: "tailored", display_status: "Not applied", fill_status: null,
  notes: "", sponsorship_evidence: "The posting says: \"Visa sponsorship is available for this role.\"",
  description: PM_DESC(j.company, "software for teams that run on data"), ...j,
});

export const DEMO_JOBS: DemoJob[] = [
  job({ id: "d1", title: "Senior Product Manager, Data Platform", company: "Northwind Analytics", location: "Remote, US",
    posted_at: "2026-12-13", match_before: 21, match_after: 44, omitted_keywords: "dbt, Snowflake",
    description: PM_DESC("Northwind Analytics", "a warehouse-native analytics platform") }),
  job({ id: "d2", title: "Product Manager, AI Assistants", company: "Brightline Health", location: "Boston, MA",
    posted_at: "2026-12-13", match_before: 16, match_after: 39, omitted_keywords: "HIPAA, clinical workflows",
    fill_status: "pending", description: PM_DESC("Brightline Health", "AI tools that help clinics answer patients faster") }),
  job({ id: "d3", title: "Product Manager, Payments Risk", company: "Ledgerline", location: "New York, NY",
    posted_at: "2026-12-12", match_before: 24, match_after: 41, omitted_keywords: "card networks",
    sponsorship: "sponsors", sponsorship_evidence: "No sponsorship statement in the posting. Ledgerline filed 140 H-1B petitions for product and engineering roles in the last 3 years (public filing data).",
    notes: "Referral: ask Sam on the risk team.", description: PM_DESC("Ledgerline", "fraud and risk tools for online payments") }),
  job({ id: "d4", title: "Technical Product Manager, Customer Data", company: "Pinecrest Retail Group", location: "Minneapolis, MN",
    posted_at: "2026-12-11", date_verified: false, match_before: 19, match_after: 35, omitted_keywords: "Segment, CDP migration",
    description: PM_DESC("Pinecrest Retail Group", "the customer data platform behind 900 stores") }),
  job({ id: "d5", title: "Product Manager, Insurance Analytics", company: "Harborview Mutual", location: "Des Moines, IA",
    posted_at: "2026-12-10", match_before: 22, match_after: 38, manual_reason: "The application form asks for a cover letter upload.",
    description: PM_DESC("Harborview Mutual", "pricing and claims analytics for insurers") }),
  job({ id: "d6", title: "Senior Product Manager, Growth", company: "Fieldnote", location: "San Francisco, CA",
    posted_at: "2026-12-09", match_before: 14, match_after: 33, display_status: "Applied", fill_status: "applied",
    omitted_keywords: "PLG, pricing pages", description: PM_DESC("Fieldnote", "a note-taking app for research teams") }),
  job({ id: "d7", title: "Product Manager, Data Products", company: "Corvid Logistics", location: "Chicago, IL",
    posted_at: "2026-12-08", match_before: 20, match_after: 37, display_status: "Interviewing",
    notes: "Recruiter screen done. Hiring manager call Dec 17.", description: PM_DESC("Corvid Logistics", "shipment tracking and forecasting") }),
  job({ id: "d8", title: "Product Owner, Reporting", company: "Summit Credit Union", location: "Denver, CO",
    posted_at: "2026-12-07", match_before: 25, match_after: 40, display_status: "Skipped",
    notes: "On-site 5 days a week.", description: PM_DESC("Summit Credit Union", "member banking and reporting") }),
  job({ id: "d9", title: "Product Manager, Machine Learning", company: "Quillworks", location: "Seattle, WA",
    posted_at: "2026-12-12", has_resume: false, status: "rejected", sponsorship: "does_not_sponsor",
    sponsorship_evidence: "The posting says: \"Applicants must be authorized to work in the US without current or future sponsorship.\"",
    description: PM_DESC("Quillworks", "ML tooling for document review").replace("Visa sponsorship is available for this role.", "Applicants must be authorized to work in the US without current or future sponsorship.") }),
  job({ id: "d10", title: "Associate Product Manager", company: "Tidewater Energy", location: "Houston, TX",
    posted_at: "2026-12-10", has_resume: false, status: "rejected", sponsorship: "does_not_sponsor",
    sponsorship_evidence: "The posting says: \"This role is not eligible for visa sponsorship.\"" }),
];

export const DEMO_VIEWS = {
  todo: { label: "To apply", match: (j: DemoJob) => j.status === "tailored" && j.display_status === "Not applied" },
  applied: { label: "Applied", match: (j: DemoJob) => ["Applied", "Interviewing", "Offer", "Rejected"].includes(j.display_status) },
  skipped: { label: "Skipped", match: (j: DemoJob) => j.display_status === "Skipped" },
  rejected: { label: "No sponsorship", match: (j: DemoJob) => j.status === "rejected" && j.display_status === "Not applied" },
} as const;
export type DemoView = keyof typeof DEMO_VIEWS;
