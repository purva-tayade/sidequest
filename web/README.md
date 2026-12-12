# sidequest website

Dashboard for the sidequest job-search agent: jobs, sponsorship evidence, tailored resumes, status and notes,
"tailor this job" requests and Claude usage. The agents keep running on your Mac (Claude Pro plan); this site only
reads and writes the shared Postgres database. Cost: $0 on Vercel Hobby + Neon's free plan.

```
Mac: sidequest run / apply / crew / worker ──sync──► Postgres (Neon) ◄── this site (Vercel)
```

## Environment variables
| Name | Where | What |
|---|---|---|
| `DATABASE_URL` | Vercel (added by the Neon integration) and `~/sidequest/.env` on the Mac | Postgres connection string |
| `APP_PASSWORD` | Vercel | the password you sign in with |
| `AUTH_SECRET` | Vercel | 64 random hex characters: `openssl rand -hex 32` |

## Local development
Uses the dev Postgres in `~/sidequest/data/pgdev` (port 54329) and `web/.env.local`.
```bash
pg_ctl -D ~/sidequest/data/pgdev -o "-p 54329 -k /tmp" -l ~/sidequest/data/pgdev.log start
DATABASE_URL=postgresql://sidequest@localhost:54329/sidequest_dev ~/sidequest/.venv/bin/python -m sidequest sync
npm run dev
```

## Deploy (Vercel CLI, no GitHub needed)
```bash
cd ~/sidequest/web
npx vercel login
npx vercel link                # create the project; root directory = this folder
# Vercel dashboard > project > Storage > Create > Neon (free) > connect: adds DATABASE_URL
npx vercel env add APP_PASSWORD production
npx vercel env add AUTH_SECRET production
npx vercel deploy --prod
```
The database tables are created by the Mac's first `sidequest sync`.
