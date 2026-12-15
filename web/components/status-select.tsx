"use client";

import { useState, useTransition } from "react";
import { updateStatus } from "@/app/actions";
import { STATUS_TONE as TONE } from "@/lib/format";

const STATUSES = ["Not applied", "Applied", "Skipped", "Interviewing", "Offer", "Rejected"];

export function StatusSelect({ id, value }: { id: string; value: string }) {
  const [pending, start] = useTransition();
  const [current, setCurrent] = useState(value);
  return (
    <select
      aria-label="Status"
      defaultValue={value}
      disabled={pending}
      onChange={(e) => {
        const v = e.target.value;
        setCurrent(v);
        start(() => updateStatus(id, v));
      }}
      className={`cursor-pointer rounded-lg border px-2.5 py-1.5 text-sm font-medium shadow-sm transition focus:ring-3 focus:ring-brand-100 focus:outline-none disabled:opacity-50 ${TONE[current] ?? TONE["Not applied"]}`}
    >
      {STATUSES.map((s) => <option key={s}>{s}</option>)}
    </select>
  );
}
