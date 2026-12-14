"use client";

import { useState, useTransition } from "react";
import { updateStatus } from "@/app/actions";

const STATUSES = ["Not applied", "Applied", "Skipped", "Interviewing", "Offer", "Rejected"];

const TONE: Record<string, string> = {
  "Not applied": "border-neutral-300 bg-white text-neutral-700",
  Applied: "border-sky-200 bg-sky-50 text-sky-800",
  Skipped: "border-neutral-200 bg-neutral-50 text-neutral-500",
  Interviewing: "border-violet-200 bg-violet-50 text-violet-800",
  Offer: "border-emerald-200 bg-emerald-50 text-emerald-800",
  Rejected: "border-rose-200 bg-rose-50 text-rose-700",
};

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
