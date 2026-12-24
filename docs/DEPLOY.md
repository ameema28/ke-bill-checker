# Deploying KE Bill Checker

The app runs on **Vercel** (Hobby plan, free, no card) as a Python Function. The code is on GitHub; Vercel
builds every push. The database is **Neon Postgres** (from M2). Docker is only for local runs and CI.
Why: [DECISIONS.md](DECISIONS.md), ADR-017.

Replace `<GITHUB_USER>` and `<URL>` with your own values.

## 1. Run with Docker on your own PC (optional)

Start Docker Desktop first.

```powershell
docker build -t ke-bill-checker .
docker run --rm -p 7860:7860 ke-bill-checker
```

Open http://localhost:7860/health. Stop the container with Ctrl+C.

## 2. Push to GitHub

Create an empty repository on GitHub (no README, licence or .gitignore), then:

```powershell
git remote add origin https://github.com/<GITHUB_USER>/ke-bill-checker.git
git push -u origin main
```

Name the branch in every push. Never use `git push --all`, `--mirror` or `--force`.
Wait for both CI jobs ("tests" and "docker") to be green.

## 3. Create the Vercel project (once)

1. Sign in at vercel.com with GitHub (Hobby plan).
2. **Add New → Project**, then **Import** the `ke-bill-checker` repository.
3. **Framework Preset:** FastAPI (detected automatically). **Root Directory:** `./`.
   Leave the build, output and install commands empty. Vercel reads `.python-version` (3.12), installs
   `requirements.txt` and finds `app` in `app/main.py`.
4. **Environment Variables:** none. M1 needs none.
5. Click **Deploy**.

After the first deploy:

- **Settings → Git:** the production branch is `main`.
- **Settings → Functions:** the region shows **Singapore (sin1)**, which comes from `vercel.json`.
- **Deployment Protection:** on Hobby, preview deployments (other branches) sit behind Vercel login.
  The production deployment (`main`) is public. Run the checks in section 5 on the production URL.

## 4. Environment variables and secrets

- **M1:** none.
- **M2:** add these by hand under **Settings → Environment Variables** (Production), then redeploy:
  - `DATABASE_URL`: the **pooled** connection string from your existing Neon project (Singapore). Its host
    contains `-pooler`.
  - `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`.
- Never put a value in git, `vercel.json`, the Dockerfile or the CI file. `.env.example` lists the names
  with placeholders only.
- `DATABASE_URL_UNPOOLED` (Neon's direct host) is only for migrations from your laptop (section 6). It is
  not set on Vercel.

## 5. Check the live link

Make the test files in a folder outside the repository. Use synthetic bills only, never a real one.

| # | Check | Expected |
|---|---|---|
| 1 | `curl.exe -i https://<URL>/health` | 200 `{"status":"ok","version":"0.3.0"}`; the `x-vercel-id` header mentions `sin1` |
| 2 | Open `https://<URL>/` in a browser | banner, privacy note, "up to 4 MB" |
| 3 | `curl.exe -F "file=@dev-01.jpg" https://<URL>/api/v1/bills/upload` (from `tools/make_bill_images.py`) | 200, `"accepted":true` |
| 4 | A `.txt` file renamed to `.jpg` | 415 `unsupported_type` |
| 5 | `fsutil file createnew big42.jpg 4404019`, then upload it (4.2 MB) | 413 `file_too_large` in **our** JSON shape |
| 6 | `fsutil file createnew big6.jpg 6291456`, then upload it (6 MB) | 413 from **Vercel** (`FUNCTION_PAYLOAD_TOO_LARGE`), not our JSON shape. Write the exact reply below. |
| 7 | `curl.exe -H "Transfer-Encoding: chunked" -F "file=@dev-01.jpg" https://<URL>/api/v1/bills/upload` | Probably cannot reach our 411: Vercel's proxy likely receives the whole body and adds a Content-Length, so expect 200. The 411 is covered by tests. Write the result below. |
| 8 | Wait more than 15 minutes, then `curl.exe -o NUL -s -w "%{time_total}" https://<URL>/health` | note the cold-start time |
| 9 | Vercel → Project → **Logs** | our lines contain only `request_id`, method, path, status, `latency_ms`, `size_bytes`, `file_type`; searching for the uploaded file name finds nothing |

### Live check results (24 Dec 2026)

Live URL: https://ke-bill-checker.vercel.app. Numbers refer to the table above.

| # | Check | Result |
|---|---|---|
| 1 | `/health` | 200 `{"status":"ok","version":"0.3.0"}`; `X-Vercel-Id: bom1::sin1` |
| 2 | Page `/` in a browser | renders with the banner, the privacy note and "up to 4 MB"; uploading `dev-01.png` in the browser showed "File accepted: PNG, about 186 KB" |
| 3 | Upload `dev-01.png` through the API | 200, accepted |
| 4 | Fake `.jpg` (text inside) | 415 `unsupported_type` |
| 5 | 4.2 MB file | 413 `file_too_large`, **our** JSON shape |
| 6 | 6 MB file | 413 from **Vercel**, plain text (see below) |
| 7 | Chunked upload, no Content-Length | not yet measured |
| 8 | Cold-start time | not yet measured |
| 9 | Vercel logs contain no file name or bill content | not yet measured |

What the results show:

- **`X-Vercel-Id: bom1::sin1`**: the first part is the edge location that received the request (Mumbai); the
  second is the region where the function ran (Singapore, from `vercel.json`).
- **Uploads work**, so Vercel forwards the `Content-Length` header to the app. The feared 411 on every upload
  (ADR-017, risks) did not happen.

**Known difference: Vercel's own 413.** A body above Vercel's 4.5 MB limit is refused by Vercel before our
code runs. The reply is plain text, not our JSON error shape:

```
Request Entity Too Large
FUNCTION_PAYLOAD_TOO_LARGE
```

Files between 4 MB and 4.5 MB reach our gate and get our JSON 413 (check 5). The page copes with both
(`app/templates/index.html` shows "The file is too large" when a 413 reply is not JSON).

## 6. Database migrations (from M2)

Migrations run **from your laptop**, never when the app starts. On Vercel they would run again on every
cold start, several at the same time.

1. In your local `.env` (git-ignored), set `DATABASE_URL_UNPOOLED` to Neon's **direct** connection string
   (host without `-pooler`). If it is missing, Alembic falls back to `DATABASE_URL`.
2. Run:

```powershell
alembic upgrade head      # apply all migrations
alembic current           # show which revision the database is at
```

Revision `0001` is empty. It only creates Alembic's own `alembic_version` table.

Known issue on Windows with Application Control: the DLL inside `psycopg-binary` may be blocked, and then
Alembic cannot connect from that PC. A workaround is needed before M2, for example installing PostgreSQL's
client library (libpq) or running Alembic in a Linux container.

## 7. Logs

**Vercel → Project → Logs** shows the function output, including our one line per request. Vercel also keeps
its own request details (such as IP address). That is the platform, not our app, and we cannot switch it
off; it is mentioned in the README.

## 8. Cold start and limits

- The first request after a quiet period is slower. Open the app a minute before a demo.
- Neon's free database also goes to sleep after about 5 minutes idle. That is why `/health` never touches
  the database.
- Request bodies above 4.5 MB are refused by Vercel. Our own limit is 4 MB.
- A request may run for at most 300 seconds.
- The disk is read-only except `/tmp`, which is temporary. The app writes nothing to disk.

## 9. Rollback

- Fastest: **Vercel → Deployments**, open an earlier working production deployment, then
  **Instant Rollback** (or **Promote to Production**).
- In git, undo the change with a new commit and push it. Vercel then deploys the result:

```powershell
git revert <commit>             # for a merge commit: git revert -m 1 <commit>
git push origin main
```
