# Deployment guide

Free stack: **Neon** (Postgres + pgvector), **Render** (API, Docker), **Vercel** (React),
**GitHub Actions** (CI + nightly refresh).

```
push to main ─► GitHub Actions CI: test + frontend + docker ─► all green?
                                                               ├─ Render deploys the API  (Auto-Deploy: After CI Checks Pass)
                                                               └─ Vercel deploys the frontend
every night 02:00 IST ─► GitHub Actions "Daily job refresh" ─► fetch, embed, flag ─► Neon
```

## 1. Render: the API
1. Render dashboard -> **New** -> **Web Service** -> connect the `career-agent-lite` repo.
2. Settings:
   | Setting | Value | Why |
   |---|---|---|
   | Name | `career-agent-api` | becomes part of the URL |
   | Region | **Singapore** | same region as Neon: fast DB queries |
   | Branch | `main` | |
   | Root Directory | `backend` | Render builds only this folder |
   | Language / Runtime | **Docker** | uses `backend/Dockerfile` |
   | Instance type | **Free** | |
3. **Environment variables** (secrets live here, never in code):
   | Key | Value |
   |---|---|
   | `DATABASE_URL` | your Neon connection string (same as in `backend/.env`) |
   | `GEMINI_API_KEY` | your Gemini key |
   | `GEMINI_TEXT_MODEL` | `gemini-3.5-flash-lite` |
   | `ALLOWED_ORIGINS` | `http://localhost:5173` for now; add the Vercel URL in step 3 |
4. **Advanced**:
   - Health Check Path: `/health`
   - Auto-Deploy: **After CI Checks Pass**
5. Create the service. When the deploy finishes, open `https://<your-service>.onrender.com/health`
   (should show `{"status":"ok"}`) and `/docs`.

Free tier facts: the service sleeps after 15 minutes without traffic and takes about a
minute to wake up; Neon also sleeps after 5 minutes idle. Open the site a minute before
a demo.

## 2. Vercel: the frontend
1. Vercel dashboard -> **Add New** -> **Project** -> import `career-agent-lite`.
2. Settings:
   - Root Directory: `frontend`
   - Framework Preset: **Vite** (detected automatically; build `npm run build`, output `dist`)
   - Environment variable: `VITE_API_URL` = your Render URL, e.g.
     `https://career-agent-api.onrender.com` (no trailing slash)
3. Deploy, then copy the site URL (e.g. `https://career-agent-lite.vercel.app`).

`VITE_` variables are baked into the JavaScript at build time, so changing it later
needs a redeploy (Vercel -> Deployments -> Redeploy).

## 3. Connect them (CORS)
Render -> your service -> Environment -> `ALLOWED_ORIGINS` =
`https://career-agent-lite.vercel.app,http://localhost:5173` (comma-separated, exact URLs,
no trailing slash). Saving restarts the service. Without this, the browser blocks the
frontend's calls to the API.

## 4. Nightly refresh: GitHub secrets
GitHub repo -> **Settings** -> **Secrets and variables** -> **Actions** -> **New repository secret**:
- `DATABASE_URL`
- `GEMINI_API_KEY`

Test it now: **Actions** -> **Daily job refresh** -> **Run workflow**. After that it runs
every night at 02:00 IST. GitHub pauses scheduled workflows after 60 days without any
repository activity; any push re-enables them.

## 5. Before sharing the link
- The demo has **no login**: a user id is the only key. Use fictional resumes (like the
  Rohan Mehta test resume) for anything public; never upload a real person's resume to
  the public demo.
- Every visitor shares one Gemini free quota; the rate limit is 10 AI calls per minute per
  visitor, and saved recommendations are reused for 12 hours.
