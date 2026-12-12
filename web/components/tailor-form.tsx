"use client";

import { useActionState } from "react";
import { requestTailor } from "@/app/actions";

export function TailorForm() {
  const [state, action, pending] = useActionState(requestTailor, undefined);
  return (
    <form action={action} className="mt-4 space-y-3 rounded-lg border border-neutral-200 bg-white p-4">
      <label className="block text-sm font-medium" htmlFor="url">Job posting link</label>
      <input id="url" name="url" type="url" required placeholder="https://job-boards.greenhouse.io/…"
        className="w-full rounded-md border border-neutral-300 px-3 py-2 text-sm" />
      <label className="block text-sm font-medium" htmlFor="writeup">
        What to emphasize for this job <span className="font-normal text-neutral-500">(optional; your saved write-up is used otherwise)</span>
      </label>
      <textarea id="writeup" name="writeup" rows={3} className="w-full rounded-md border border-neutral-300 px-3 py-2 text-sm" />
      <div className="flex items-center gap-3">
        <button disabled={pending} className="rounded-md bg-neutral-900 px-3 py-2 text-sm text-white disabled:opacity-50">
          {pending ? "Queuing…" : "Tailor my resume"}
        </button>
        {state?.error && <span className="text-sm text-red-600">{state.error}</span>}
        {state?.ok && <span className="text-sm text-green-700">{state.ok}</span>}
      </div>
    </form>
  );
}
