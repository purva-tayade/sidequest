import { LoginForm } from "./login-form";

export default function LoginPage() {
  return (
    <main className="mx-auto mt-24 w-full max-w-sm px-6">
      <h1 className="text-xl font-semibold">sidequest</h1>
      <p className="mt-1 text-sm text-neutral-500">Your job search dashboard</p>
      <LoginForm />
    </main>
  );
}
