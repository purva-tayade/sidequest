"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { refresh } from "next/cache";
import { COOKIE, MAX_AGE_S, createToken, safeEqual } from "@/lib/session-token";
import * as data from "@/lib/data";

export type FormState = { error?: string; ok?: string } | undefined;

export async function login(_: FormState, form: FormData): Promise<FormState> {
  const expected = process.env.APP_PASSWORD;
  if (!expected) return { error: "APP_PASSWORD is not configured on the server." };
  if (!(await safeEqual(String(form.get("password") ?? ""), expected))) {
    await new Promise((r) => setTimeout(r, 800)); // slow down guessing
    return { error: "Wrong password." };
  }
  (await cookies()).set(COOKIE, await createToken(), {
    httpOnly: true, secure: process.env.NODE_ENV === "production", sameSite: "lax", path: "/", maxAge: MAX_AGE_S,
  });
  redirect("/");
}

export async function logout() {
  (await cookies()).delete(COOKIE);
  redirect("/login");
}

export async function updateStatus(id: string, status: string) {
  await data.setStatus(id, status as data.UserStatus); // checks sign-in and the status value
  refresh();
}

export async function saveNotes(_: FormState, form: FormData): Promise<FormState> {
  await data.setNotes(String(form.get("id")), String(form.get("notes") ?? ""));
  refresh();
  return { ok: "Saved" };
}

export async function requestTailor(_: FormState, form: FormData): Promise<FormState> {
  const url = String(form.get("url") ?? "").trim();
  const writeup = String(form.get("writeup") ?? "").trim() || null;
  if (!/^https?:\/\/\S+$/.test(url)) return { error: "Enter the full job posting link, starting with https://" };
  await data.addRequest(url, writeup);
  refresh();
  return { ok: "Queued. Your Mac picks it up within a few minutes when it's awake." };
}

export async function requestFill(_: FormState, form: FormData): Promise<FormState> {
  const error = await data.addFill(String(form.get("id") ?? "")); // checks sign-in
  refresh();
  return error ? { error } : { ok: "Queued for your Mac." };
}
