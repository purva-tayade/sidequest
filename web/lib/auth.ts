import "server-only";
import { cookies } from "next/headers";
import { io } from "next/cache";
import { redirect } from "next/navigation";
import { COOKIE, verifyToken } from "./session-token";

/** Every page and server action calls this: Proxy's redirect alone doesn't protect server actions. */
export async function requireUser(): Promise<void> {
  await io(); // the session check reads the current time (expiry), so it must run at request time
  const token = (await cookies()).get(COOKIE)?.value;
  if (!(await verifyToken(token))) redirect("/login");
}

export async function isSignedIn(): Promise<boolean> {
  await io();
  return verifyToken((await cookies()).get(COOKIE)?.value);
}
