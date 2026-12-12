import "server-only";
import postgres from "postgres";

// One pool per server instance. prepare:false keeps it compatible with Neon's pooled (PgBouncer) connections.
const url = process.env.DATABASE_URL;
if (!url) throw new Error("DATABASE_URL is not set");

declare global {
  var __sql: ReturnType<typeof postgres> | undefined;
}
export const sql = globalThis.__sql ?? postgres(url, { max: 5, prepare: false, idle_timeout: 20 });
if (process.env.NODE_ENV !== "production") globalThis.__sql = sql;
