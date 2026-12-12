import Link from "next/link";
import { logout } from "../actions";

export default function AppLayout({ children }: LayoutProps<"/">) {
  return (
    <>
      <header className="border-b border-neutral-200 bg-white">
        <nav className="mx-auto flex max-w-7xl items-center gap-6 px-6 py-3 text-sm">
          <Link href="/" className="font-semibold">sidequest</Link>
          <Link href="/" className="text-neutral-600 hover:text-neutral-900">Jobs</Link>
          <Link href="/tailor" className="text-neutral-600 hover:text-neutral-900">Tailor a job</Link>
          <Link href="/usage" className="text-neutral-600 hover:text-neutral-900">Usage</Link>
          <form action={logout} className="ml-auto">
            <button className="text-neutral-500 hover:text-neutral-900">Sign out</button>
          </form>
        </nav>
      </header>
      <main className="mx-auto w-full max-w-7xl flex-1 px-6 py-6">{children}</main>
    </>
  );
}
