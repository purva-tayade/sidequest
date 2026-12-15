import Link from "next/link";
import { Logo } from "@/components/ui";
import { LoginForm } from "./login-form";

export default function LoginPage() {
  return (
    <main className="flex flex-1 items-center justify-center px-6 py-16">
      <div className="w-full max-w-sm">
        <div className="flex flex-col items-center text-center">
          <Logo size="lg" />
          <p className="mt-2 text-sm text-neutral-500">Your job search dashboard</p>
        </div>
        <div className="card mt-8 p-6">
          <LoginForm />
        </div>
        <p className="mt-6 text-center text-sm text-neutral-500">
          Just looking? <Link href="/demo" className="link font-medium">See the demo with sample data →</Link>
        </p>
      </div>
    </main>
  );
}
