"use client";

import { useActionState } from "react";
import { saveNotes } from "@/app/actions";

export function NotesForm({ id, notes }: { id: string; notes: string }) {
  const [state, action, pending] = useActionState(saveNotes, undefined);
  return (
    <form action={action} className="mt-3">
      <input type="hidden" name="id" value={id} />
      <textarea name="notes" defaultValue={notes} rows={4} maxLength={5000} placeholder="Recruiter, referral, follow-up date…"
        className="input" />
      <div className="mt-3 flex items-center gap-3">
        <button disabled={pending} className="btn-secondary">
          {pending ? "Saving…" : "Save notes"}
        </button>
        {state?.ok && !pending && <span className="text-sm text-emerald-700">✓ {state.ok}</span>}
      </div>
    </form>
  );
}
