"use client";

import { useTransition } from "react";
import { updateStatus } from "@/app/actions";

const STATUSES = ["Not applied", "Applied", "Skipped", "Interviewing", "Offer", "Rejected"];

export function StatusSelect({ id, value }: { id: string; value: string }) {
  const [pending, start] = useTransition();
  return (
    <select
      aria-label="Status"
      defaultValue={value}
      disabled={pending}
      onChange={(e) => {
        const v = e.target.value;
        start(() => updateStatus(id, v));
      }}
      className="rounded border border-neutral-300 bg-white px-2 py-1 text-sm disabled:opacity-50"
    >
      {STATUSES.map((s) => <option key={s}>{s}</option>)}
    </select>
  );
}
