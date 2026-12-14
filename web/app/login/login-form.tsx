"use client";

import { useActionState } from "react";
import { login } from "../actions";

export function LoginForm() {
  const [state, action, pending] = useActionState(login, undefined);
  return (
    <form action={action} className="space-y-4">
      <label className="block text-sm font-medium text-neutral-800" htmlFor="password">Password</label>
      <input id="password" name="password" type="password" required autoFocus autoComplete="current-password"
        className="input mt-1.5" />
      {state?.error && <p className="text-sm text-rose-600">{state.error}</p>}
      <button disabled={pending} className="btn-primary w-full">
        {pending ? "Signing in…" : "Sign in"}
      </button>
    </form>
  );
}
