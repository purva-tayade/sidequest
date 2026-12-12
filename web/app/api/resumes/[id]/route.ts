import { getResume } from "@/lib/data";

export async function GET(_req: Request, ctx: RouteContext<"/api/resumes/[id]">) {
  const resume = await getResume((await ctx.params).id); // checks sign-in
  if (!resume) return new Response("Not found", { status: 404 });
  const name = resume.filename.replace(/[^\w.\-]+/g, "_");
  return new Response(new Uint8Array(resume.content), {
    headers: {
      "Content-Type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      "Content-Disposition": `attachment; filename="${name}"`,
      "Cache-Control": "private, no-store",
    },
  });
}
