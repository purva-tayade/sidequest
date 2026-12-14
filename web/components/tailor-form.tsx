"use client";

import { useActionState } from "react";
import { requestTailor } from "@/app/actions";

export function TailorForm() {
  const [state, action, pending] = useActionState(requestTailor, undefined);
  return (
    <form action={action} className="card mt-6 space-y-4 p-5">
      <div>
      <label className="block text-sm font-medium text-neutral-800" htmlFor="url">Job posting link</label>
      <input id="url" name="url" type="url" required placeholder="https://job-boards.greenhouse.io/…"
        className="input mt-1.5" />
      </div>
      <div>
      <label className="block text-sm font-medium text-neutral-800" htmlFor="writeup">
        What to emphasize for this job <span className="font-normal text-neutral-500">(optional; your saved write-up is used otherwise)</span>
      </label>
      <textarea id="writeup" name="writeup" rows={3} className="input mt-1.5" />
      </div>
      <div className="flex items-center gap-3">
        <button disabled={pending} className="btn-primary">
          {pending ? "Queuing…" : "Tailor my resume"}
        </button>
        {state?.error && <span className="text-sm text-rose-600">{state.error}</span>}
        {state?.ok && <span className="text-sm text-emerald-700">{state.ok}</span>}
      </div>
    </form>
  );
}
