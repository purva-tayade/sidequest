"use client";

import Link from "next/link";
import { Suspense } from "react";
import { usePathname } from "next/navigation";

const LINKS = [
  { href: "/", label: "Jobs", active: (p: string) => p === "/" || p.startsWith("/jobs") },
  { href: "/tailor", label: "Tailor a job", active: (p: string) => p.startsWith("/tailor") },
  { href: "/usage", label: "Usage", active: (p: string) => p.startsWith("/usage") },
];

export function NavLinks() {
  return (
    <Suspense fallback={<Links path="" />}>
      <ActiveLinks />
    </Suspense>
  );
}

function ActiveLinks() {
  return <Links path={usePathname()} />;
}

function Links({ path }: { path: string }) {
  return (
    <div className="flex items-center gap-1">
      {LINKS.map((l) => {
        const on = l.active(path);
        return (
          <Link key={l.href} href={l.href} aria-current={on ? "page" : undefined}
            className={`rounded-md px-3 py-1.5 text-sm font-medium transition ${on ? "bg-neutral-900/5 text-neutral-900" : "text-neutral-500 hover:bg-neutral-900/5 hover:text-neutral-900"}`}>
            {l.label}
          </Link>
        );
      })}
    </div>
  );
}
