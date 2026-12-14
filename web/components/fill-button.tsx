"use client";

import { useActionState } from "react";
import { requestFill } from "@/app/actions";

const STATUS: Record<string, { text: string; tone: string; title: string }> = {
  pending: { text: "Waiting for Mac", tone: "text-amber-600", title: "Your Mac checks every 5 minutes while it's awake, then opens the form in Chrome." },
  open: { text: "Open on Mac", tone: "text-blue-700", title: "Filled in Chrome on your Mac. Check every field and click Submit yourself." },
  applied: { text: "Submitted", tone: "text-emerald-700", title: "Submitted in Chrome; marked as Applied." },
  closed: { text: "Not submitted", tone: "text-neutral-500", title: "The Chrome window was closed without submitting." },
  failed: { text: "Couldn't fill", tone: "text-rose-600", title: "" },
};

/** "Auto-fill on my Mac" for one row of the jobs table, with the latest request's status. */
export function FillButton({ id, status, error }: { id: string; status: string | null; error: string | null }) {
  const [state, action, pending] = useActionState(requestFill, undefined);
  const busy = status === "pending" || status === "open";
  const s = status ? STATUS[status] : undefined;
  return (
    <form action={action} className="mt-1 flex flex-col items-start gap-0.5">
      <input type="hidden" name="id" value={id} />
      {!busy && (
        <button disabled={pending} className="whitespace-nowrap rounded-md border border-neutral-300 bg-white px-2 py-1 text-xs font-medium text-neutral-700 shadow-sm transition hover:border-brand-500 hover:text-brand-800 disabled:opacity-50">
          {pending ? "Queuing…" : status ? "Auto-fill again" : "Auto-fill on my Mac"}
        </button>
      )}
      {s && <span className={`whitespace-nowrap text-xs ${s.tone}`} title={error || s.title}>{s.text}{error ? " ⓘ" : ""}</span>}
      {state?.error && <span className="text-xs text-rose-600">{state.error}</span>}
    </form>
  );
}
