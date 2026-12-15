import type { Metadata } from "next";
import Link from "next/link";
import { Logo } from "@/components/ui";

export const metadata: Metadata = {
  title: "sidequest demo",
  description: "A read-only demo of sidequest's job dashboard, with sample data.",
};

const CASE_STUDY = "https://purva-tayade.github.io/work/sidequest/";

export default function DemoLayout({ children }: LayoutProps<"/demo">) {
  return (
    <>
      <div className="bg-neutral-900 px-6 py-2 text-center text-xs text-neutral-300">
        <span className="font-medium text-brand-300">Demo</span> · sample jobs from made-up companies. Read-only: status changes,
        notes, resume downloads and auto-fill are turned off.{" "}
        <a href={CASE_STUDY} className="font-medium text-white underline decoration-brand-400 underline-offset-2">How it works ↗</a>
      </div>
      <header className="sticky top-0 z-10 border-b border-neutral-200/70 bg-white/75 backdrop-blur-md">
        <nav className="mx-auto flex max-w-7xl items-center gap-6 px-6 py-3">
          <Link href="/demo" aria-label="sidequest demo home"><Logo /></Link>
          <Link href="/demo" className="rounded-md bg-neutral-900/5 px-3 py-1.5 text-sm font-medium text-neutral-900">Jobs</Link>
          <a href="https://github.com/purva-tayade/sidequest" className="ml-auto rounded-md px-3 py-1.5 text-sm text-neutral-500 transition hover:bg-neutral-900/5 hover:text-neutral-900">
            Code on GitHub ↗
          </a>
        </nav>
      </header>
      <main className="mx-auto w-full max-w-7xl flex-1 px-6 py-8">{children}</main>
    </>
  );
}
