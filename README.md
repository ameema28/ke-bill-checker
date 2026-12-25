# KE Bill Checker

**Unofficial — not affiliated with K-Electric.** Information only, not financial or legal advice.

- Live app: https://ke-bill-checker.vercel.app (free hosting: the first visit after a quiet spell can be slow)
- CI status: [![CI](https://github.com/ameema28/ke-bill-checker/actions/workflows/ci.yml/badge.svg)](https://github.com/ameema28/ke-bill-checker/actions/workflows/ci.yml)

Deployed on Vercel; Docker is for local runs and CI.

## The problem

A Karachi residential electricity bill has slab rates, fixed charges, adjustments, surcharges and taxes.
Most people cannot tell whether the arithmetic adds up or whether the official rate was used.

## Planned flow

Upload a bill → AI reads the numbers → you correct them → plain Python checks them → plain-language report
("OK / Worth checking / Can't check") → optional complaint draft for flagged items only.

| Feature | What it adds | Status |
|---|---|---|
| F1 | Web app, health check, upload checks, Docker, CI, deployment | deployed (24 Dec 2026) |
| F2 | AI reads the numbers (Gemini, with Claude as fallback), cost log and daily cap | built (25 Dec 2026); live after the steps in [docs/DEPLOY.md](docs/DEPLOY.md) section 4 |
| F3 | Correction form, arithmetic checks, polite refusals | planned |
| F4 | Official rate checks, expected vs charged, report | planned |
| F5 | Complaint draft | planned |

## What works today

- A page where you upload a JPEG, PNG or PDF of your bill (up to 4 MB) and press **Read my bill**. An AI
  service reads the billing figures, and the page shows them in read-only tables: bill details, meter,
  charges, taxes, totals and usage history. A blank MDI, Units or Rate cell shows a dash (–); any other
  value the AI could not find shows as "Not found on the bill". Amounts, subtotals and totals are shown
  with commas and 2 decimals (12,020.24); rates, units and readings are shown as printed.
  The page says which AI read the bill and asks you to compare the numbers with your bill. Nothing is
  checked yet: that comes with F3 and F4.
- `POST /api/v1/bills/extract` does the same for programs. It replies
  `{"document_type": "ke_bill" | "other_bill" | "not_a_bill", "bill": {...} or null, "read_by": "gemini" | "claude"}`.
  `bill` is null for another company's bill or a file that is not a bill.
- Every request to the AI is logged (time, service, model, outcome, time taken, tokens, cost) and counted
  against a daily cost cap and a per-minute limit (see below).
- `POST /api/v1/bills/upload` (from F1) still checks size and type only, with no AI call.
- `GET /health` returns the status and version. It does not depend on the database.

The file type is decided by the file's first bytes, not by its name. Errors always have the shape
`{"error": {"code": "...", "message": "..."}}`:

| HTTP code | When |
|---|---|
| 400 | the file is empty |
| 411 | the request does not state its size |
| 413 | the file is larger than 4 MB |
| 415 | not a JPEG, PNG or PDF |
| 422 | no file was sent; or a PDF with more than 3 pages, or one that cannot be opened (no AI call is made) |
| 429 | today's cost cap is reached, or too many reads in the last minute (with a `Retry-After` header) |
| 503 | no AI service could read the bill, or the usage log (database) cannot be reached, so the cap cannot be checked and no AI call is made |
| 500 | a bug on our side (no internal details are shown) |

## Privacy and data policy

This is the text the page shows (from [docs/LEGAL_TEXT.md](docs/LEGAL_TEXT.md)):

**What happens to your bill**
- To read your bill, we send the whole image or PDF to an AI service: Google Gemini, or Anthropic Claude if
  Gemini is down. That includes anything printed on it, such as your name and account number. That
  service's own data policy applies (link in the README).
- So please black out your name, address, account number and CNIC (if shown) before uploading.
- We never extract, store or log personal details. We only read the billing figures (units, charges,
  taxes, dates).
- We do not save your bill photo or PDF. It stays in memory and is dropped as soon as it has been read.
- We keep a small technical log (time, which AI service, how long it took, cost, success/failure). It never
  contains numbers or text from your bill.
- Please don't upload anyone else's bill without their permission.

**The AI services' data policies** (what they do with the file we send):

- **Google Gemini:** [Gemini API Additional Terms of Service](https://aistudio.google.com/docs/terms),
  section "How Google Uses Your Data". The rules differ by account type. On **unpaid** (free-tier) use,
  Google may use what is sent to improve its products, and human reviewers may read it. Google asks people
  not to send personal information there. On **paid** use (a Cloud project with billing), Google does not
  use it to improve its products and keeps it only for a limited time to detect abuse.
- **Anthropic Claude:** [Commercial Terms](https://www.anthropic.com/legal/commercial-terms) ("Anthropic may
  not train models on Customer Content") and
  [how long API data is kept](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data)
  (normally deleted within 30 days).

Summaries checked on 25 Dec 2026. The linked pages are what counts. This is the main reason the page asks
you to black out your personal details before uploading.

Also:

- Our own request log line has the request id, path, status, time taken, file size and file type. It never
  has the file name, the file or the figures.
- The hosting platform (Vercel) keeps its own request logs, such as IP address, page and time. We cannot
  switch those off.

## Daily cost cap

The app reads bills with paid AI keys from a public link, so spending is limited before every call:

- **Daily cap:** once today's logged cost reaches `DAILY_COST_CAP_USD` (default $0.50, the day starts at
  00:00 Pakistan time), new reads get 429 `daily_cap_reached` until midnight.
- **Per minute:** at most `MAX_CALLS_PER_MINUTE` (default 10) AI calls start in any 60 seconds, for all users
  together. More get 429 `too_many_requests`.
- Each call first **reserves** a row in the request log, in one short locked database transaction that
  also checks both limits. So many people at once cannot all slip past the limit. If the database cannot
  be reached, no AI call is made (503).
- One read gets at most two tries per AI service and 60 seconds in total.

Why it works this way: [docs/DECISIONS.md](docs/DECISIONS.md), ADR-018.

## Tech stack

| Tool | Why |
|---|---|
| Python 3.12 | readable, and the language of the checks and tests; the version Vercel runs |
| FastAPI + Pydantic | small web framework with strict validation of data |
| Jinja2 | simple HTML pages without a separate frontend |
| Uvicorn | the server that runs the app locally and in Docker |
| pytest | automated tests |
| google-genai, anthropic | official SDKs for Gemini (reads the bill) and Claude (fallback); loaded only when a bill is read |
| pypdf | counts a PDF's pages before any AI call |
| Pillow | draws the synthetic test bills |
| Vercel (Hobby) | free hosting; the app runs as a Python Function |
| Neon Postgres | free database for the request log, which also enforces the cost cap |
| SQLAlchemy + Alembic | talk to the database and change its tables step by step |
| Docker | the same environment for local runs and the CI smoke test |
| GitHub Actions | runs the tests and a container check on every push |

## Run it locally (Windows PowerShell)

Needs Python 3.12.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
uvicorn app.main:app --port 7860
```

Then open http://localhost:7860. The page and `/health` work with no key and no database. **Read my bill**
then answers 503 "database_unavailable", because without the request log the cost cap cannot be checked.
To really read a bill you need an AI key and a Postgres database with the `request_log` table, so
the easiest way is Docker (below).

`requirements.txt` lists what the running app needs (Vercel and Docker install it);
`requirements-dev.txt` adds the test, tool and migration packages.

## Run it with Docker

```powershell
docker build -t ke-bill-checker .
docker run --rm -p 7860:7860 --env-file .env ke-bill-checker
```

`--env-file .env` passes your own settings (`DATABASE_URL`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`) into the
container. Leave it out to run without them. Write the values without quotes, because Docker keeps quotes
as part of the value. With real keys and the Neon database, every local read is a real, paid call that
counts against the same daily cap as the live app. Details: [docs/DEPLOY.md](docs/DEPLOY.md) section 1.

## Run the tests

```powershell
python -m pytest -v
```

The tests make no network calls and no real AI call: the AI services are replaced by scripted fakes. The
tests in `tests/postgres` need a local throwaway Postgres (`TEST_DATABASE_URL`). Without one they skip;
in CI they run against a `postgres:18` service, the same major version as Neon.

## Project structure

```
app/            the application
  api/          routes: pages, health, upload, extract
  core/         settings, errors, upload size limit, request log line, database connection
  models/       reply shapes (api.py) and database tables (db.py: request_log)
  services/     upload rules, extraction chain, AI adapters, prices, request log and limits
  templates/    the HTML page
  schemas.py    the bill fields the AI extracts (no personal fields)
migrations/     database changes (Alembic), run by hand, never by the app
tests/          unit, integration and Postgres tests
tools/          synthetic bill images, golden set fix scripts, try_extract (one real read, by hand)
eval/           golden set and its SHA-256
tariffs/        rate sources (rate files arrive with F4)
docs/           requirements, decisions, bill layout, legal text, deployment
vercel.json     Vercel region and files left out of the deployed function
```

## Evaluation

Golden set v1 has 30 synthetic cases (15 dev / 15 held-out). It was written before any measurement and is
frozen by SHA-256: a test fails if the file changes. Corrections made before the freeze are recorded in
[docs/DECISIONS.md](docs/DECISIONS.md) (ADR-005).

**No accuracy results yet.** Extraction is built, but it has not been measured. The evaluation on the
held-out cases is milestone M5, and it uses a scoring rule fixed in advance (ADR-018). Until then, treat
every number the app shows as "to be compared with your bill".

To draw the synthetic bill images (git ignores them):

```powershell
python tools/make_bill_images.py --split all --out eval/images
```

## Known limitations

- The AI can misread a number. Accuracy has not been measured yet (M5). There is no correction form and no
  check of the figures yet (F3, F4).
- The whole file goes to the AI service, including any personal details printed on it. Only blacking them
  out before uploading stops that.
- The cost cap and the per-minute limit are shared by everyone: one person can use up the day. A limit per
  user comes later (F4).
- The cap counts costs after each call. Calls still running are not counted yet, and a call that timed out
  has no known cost, so the real spend can go slightly over the cap.
- Logged costs use paid-tier prices. On a free-tier key they overstate the real cost.
- A read can take up to about a minute. If Vercel stops a request (504), the page shows "took too long".
- Only JPEG, PNG and PDF (at most 3 pages), up to 4 MB.
- Files over 4.5 MB are refused by Vercel itself, before our app sees them. That reply is not in our JSON
  error shape; the page still shows a clear "too large" message.
- The first request after a quiet period is slower (cold start), and so is the first read after Neon's
  database has gone to sleep.
- Vercel keeps its own platform request logs.
- Only residential bills without time-of-use meters are planned.

## More

- Decisions and their reasons: [docs/DECISIONS.md](docs/DECISIONS.md)
- Requirements: [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md)
- Deployment: [docs/DEPLOY.md](docs/DEPLOY.md)

Built with AI coding assistance (Claude Code); every change reviewed and tested by me.

## Disclaimer

Unofficial — not affiliated with K-Electric. Information only, not financial or legal advice. For an
official answer, contact K-Electric (118) or NEPRA.
