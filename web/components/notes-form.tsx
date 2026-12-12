"use client";

import { useActionState } from "react";
import { saveNotes } from "@/app/actions";

export function NotesForm({ id, notes }: { id: string; notes: string }) {
  const [state, action, pending] = useActionState(saveNotes, undefined);
  return (
    <form action={action} className="mt-2">
      <input type="hidden" name="id" value={id} />
      <textarea name="notes" defaultValue={notes} rows={4} maxLength={5000} placeholder="Recruiter, referral, follow-up date…"
        className="w-full rounded-md border border-neutral-300 bg-white px-3 py-2 text-sm" />
      <div className="mt-2 flex items-center gap-3">
        <button disabled={pending} className="rounded-md border border-neutral-300 bg-white px-3 py-1.5 text-sm disabled:opacity-50">
          {pending ? "Saving…" : "Save notes"}
        </button>
        {state?.ok && !pending && <span className="text-sm text-green-700">{state.ok}</span>}
      </div>
    </form>
  );
}
