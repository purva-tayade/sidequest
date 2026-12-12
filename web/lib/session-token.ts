// Signed session cookie: "<expiry ms>.<HMAC-SHA256 signature>". Web Crypto, so it runs in Proxy and on the server.
export const COOKIE = "sq_session";
export const MAX_AGE_S = 60 * 60 * 24 * 30; // 30 days

const enc = new TextEncoder();

async function hmac(data: string): Promise<string> {
  const secret = process.env.AUTH_SECRET;
  if (!secret || secret.length < 32) throw new Error("AUTH_SECRET must be set (32+ characters)");
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, enc.encode(data));
  return btoa(String.fromCharCode(...new Uint8Array(sig))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export async function createToken(): Promise<string> {
  const exp = Date.now() + MAX_AGE_S * 1000;
  return `${exp}.${await hmac(`sidequest:${exp}`)}`;
}

export async function verifyToken(token: string | undefined): Promise<boolean> {
  if (!token) return false;
  const [exp, sig] = token.split(".");
  if (!exp || !sig || !(Number(exp) > Date.now())) return false;
  return timingSafeEqual(sig, await hmac(`sidequest:${exp}`));
}

// Compares HMACs of both strings, so timing reveals nothing about either input.
export async function safeEqual(a: string, b: string): Promise<boolean> {
  return timingSafeEqual(await hmac(`cmp:${a}`), await hmac(`cmp:${b}`));
}

function timingSafeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}
