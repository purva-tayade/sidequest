import { STATUS_TONE } from "@/lib/format";

const OFF = "Turned off in the demo";

/** The status dropdown, shown but not editable. */
export function DemoStatus({ value }: { value: string }) {
  return (
    <span title={OFF} className={`inline-block cursor-not-allowed rounded-lg border px-2.5 py-1.5 text-sm font-medium whitespace-nowrap shadow-sm ${STATUS_TONE[value] ?? STATUS_TONE["Not applied"]}`}>
      {value} <span className="text-neutral-400">▾</span>
    </span>
  );
}

/** A disabled stand-in for a button or link that does something real on the private site. */
export function Disabled({ children, className }: { children: React.ReactNode; className: string }) {
  return <button type="button" disabled title={OFF} className={`${className} cursor-not-allowed opacity-60`}>{children}</button>;
}
