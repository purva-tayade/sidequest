import { NextResponse, type NextRequest } from "next/server";
import { COOKIE, verifyToken } from "@/lib/session-token";

// First line of defense: send signed-out visitors to /login. Pages and server actions check again themselves.
export async function proxy(request: NextRequest) {
  if (await verifyToken(request.cookies.get(COOKIE)?.value)) return NextResponse.next();
  return NextResponse.redirect(new URL("/login", request.url));
}

export const config = {
  matcher: ["/((?!login|demo|_next/static|_next/image|favicon.ico).*)"],
};
