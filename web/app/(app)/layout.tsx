import Link from "next/link";
import { logout } from "../actions";
import { NavLinks } from "@/components/nav-links";
import { Logo } from "@/components/ui";

export default function AppLayout({ children }: LayoutProps<"/">) {
  return (
    <>
      <header className="sticky top-0 z-10 border-b border-neutral-200/70 bg-white/75 backdrop-blur-md">
        <nav className="mx-auto flex max-w-7xl items-center gap-6 px-6 py-3">
          <Link href="/" aria-label="sidequest home"><Logo /></Link>
          <NavLinks />
          <form action={logout} className="ml-auto">
            <button className="rounded-md px-3 py-1.5 text-sm text-neutral-500 transition hover:bg-neutral-900/5 hover:text-neutral-900">Sign out</button>
          </form>
        </nav>
      </header>
      <main className="mx-auto w-full max-w-7xl flex-1 px-6 py-8">{children}</main>
    </>
  );
}
